"""S6: annotate positions with KataGo analysis engine (chunked, resumable).

Layer A: first 50 moves, maxVisits=1 + includePolicy -> full 362-float policy
Layer B: 8 sampled positions per game, maxVisits=32      -> winrate / scoreLead
Layer C: every move of a small sample, maxVisits=200     -> deep eval set

Query id encodes the move actually played:  "<game>:<turn>:<gtp>"
so the played move's own policy prior and rank can be recovered.

Usage:
  python s6_annotate.py --layer A --visits 1                 # full, resumable
  python s6_annotate.py --layer B --visits 32
"""
import os, sys, json, subprocess, time, argparse

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ROOT = _BASE
WORK = os.path.join(ROOT, "_work")
ENG = os.path.join(ROOT, "engine")
KATAGO = os.path.join(ENG, "katago.exe")
MODEL = os.path.join(ENG, "b18c384.bin.gz")
CFG = os.path.join(ENG, "analysis_s1.cfg")

GTP_COLS = "ABCDEFGHJKLMNOPQRST"


def sgf_to_gtp(coord):
    if not coord:
        return "pass"
    if len(coord) != 2:
        return None
    x = ord(coord[0]) - 97
    y = ord(coord[1]) - 97
    if not (0 <= x < 19 and 0 <= y < 19):
        return None
    return GTP_COLS[x] + str(19 - y)


def idx_to_gtp(i):
    if i >= 361:
        return "pass"
    x, y = i % 19, i // 19
    return GTP_COLS[x] + str(19 - y)


def split_mv(s):
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c not in "BW":
            i += 1
            continue
        if i + 2 <= n - 1 and all("a" <= ch <= "t" for ch in s[i + 1:i + 3]):
            out.append((c, s[i + 1:i + 3]))
            i += 3
        else:
            out.append((c, ""))
            i += 1
    return out


def pick_turns(nm, layer):
    if layer == "A":
        return list(range(1, min(50, nm)))
    if layer == "M":
        # 10 opening positions + 14 spread over the rest of the game
        early = [1, 2, 3, 4, 5, 6, 7, 8, 10, 12]
        rest = [min(max(13, round(12 + (nm - 13) * k / 13.0)), nm - 1) for k in range(14)]
        return sorted({t for t in early + rest if 0 < t < nm})
    if layer == "B":
        pts = [int(round(k * nm / 8.0)) for k in range(1, 9)]
        return sorted({min(p, nm - 1) for p in pts if 0 < p < nm})
    return list(range(1, nm))


def load_moves():
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    return mv


def iter_games(limit):
    n = 0
    with open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            if (g.get("year") or 0) < 2010:
                continue
            if not (120 <= (g.get("moves") or 0) <= 400):
                continue
            yield g
            n += 1


def slim(r, keep=8):
    """Compact a raw analysis result into style-modelling fields."""
    rid = r.get("id", "")
    parts = rid.split(":")
    gid, turn, played = parts[0], int(parts[1]), parts[2] if len(parts) > 2 else ""
    out = {"g": gid, "t": turn, "pv": played}

    pol = r.get("policy")
    if pol:
        cand = [(idx_to_gtp(i), pol[i]) for i in range(min(361, len(pol)))]
        cand.sort(key=lambda z: -z[1])
        out["top"] = [[m, round(p, 4)] for m, p in cand[:keep]]
        pr = next((p for m, p in cand if m == played), 0.0)
        out["pr"] = round(pr, 6)
        out["rk"] = next((k + 1 for k, (m, _) in enumerate(cand) if m == played), None)
        out["ent"] = round(-sum(p * __import__("math").log(p) for _, p in cand if p > 1e-9), 3)
    else:
        mi = sorted(r.get("moveInfos") or [], key=lambda m: -m.get("prior", 0))[:keep]
        out["top"] = [[m.get("move"), round(m.get("prior", 0), 4)] for m in mi]
        pr = next((m.get("prior", 0) for m in mi if m.get("move") == played), 0.0)
        out["pr"] = round(pr, 6)
        out["rk"] = next((k + 1 for k, m in enumerate(mi) if m.get("move") == played), None)

    if "rootInfo" in r and not pol:      # winrate only meaningful for searched layers
        ri = r["rootInfo"]
        out["wr"] = round(ri.get("winrate", 0), 4)
        out["sl"] = round(ri.get("scoreLead", 0), 2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layer", default="A")
    ap.add_argument("--visits", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--chunk", type=int, default=1000)
    ap.add_argument("--out", default="")
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--cfg", default="")
    args = ap.parse_args()
    global CFG
    if args.cfg:
        CFG = args.cfg

    tag = f"{args.layer}_v{args.visits}"
    out_path = args.out or os.path.join(WORK, f"annot_{tag}.jsonl")
    done_path = os.path.join(WORK, f"annot_{tag}.done")
    qpath = os.path.join(WORK, f"q_{tag}.txt")
    rpath = os.path.join(WORK, f"q_{tag}.out")
    want_policy = args.layer in ("A", "M")

    done = set()
    if os.path.exists(done_path):
        done = {l.strip() for l in open(done_path, encoding="utf-8") if l.strip()}
    print(f"layer={args.layer} visits={args.visits} policy={want_policy} "
          f"resume_done={len(done)} -> {out_path}", flush=True)

    mv = load_moves()
    buf, buf_ids = [], []
    total_q = total_r = 0
    ngames = 0
    t0 = time.time()

    def flush():
        nonlocal total_q, total_r
        if not buf:
            return
        with open(qpath, "w", encoding="utf-8") as f:
            for q in buf:
                f.write(json.dumps(q) + "\n")
        with open(qpath, "r", encoding="utf-8") as qf, open(rpath, "w", encoding="utf-8") as rf:
            p = subprocess.run([KATAGO, "analysis", "-model", MODEL, "-config", CFG],
                               stdin=qf, stdout=rf, stderr=subprocess.DEVNULL)
        if p.returncode != 0:
            sys.exit(f"!! katago exit {p.returncode}")
        with open(rpath, encoding="utf-8") as rf, \
                open(out_path, "a", encoding="utf-8") as of, \
                open(done_path, "a", encoding="utf-8") as df:
            for line in rf:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                of.write(json.dumps(r if args.raw else slim(r), ensure_ascii=False) + "\n")
                total_r += 1
            for gid in buf_ids:
                df.write(gid + "\n")
        total_q += len(buf)
        buf.clear()
        buf_ids.clear()

    for g in iter_games(0):
        if args.limit and ngames >= args.limit:
            break
        gid = g["id"]
        if gid in done:
            continue
        mvs = split_mv(mv.get(gid, ""))
        if not mvs:
            continue
        gtp = [sgf_to_gtp(c) for _, c in mvs]
        if any(p is None for p in gtp):
            continue
        komi = g.get("komi") if g.get("komi") is not None else 7.5
        turns = pick_turns(len(mvs), args.layer)
        if not turns:
            continue
        for t in turns:
            q = dict(id=f"{gid}:{t}:{gtp[t]}",
                     moves=[[mvs[i][0], gtp[i]] for i in range(t)],
                     rules="chinese", komi=komi, boardXSize=19, boardYSize=19,
                     analyzeTurns=[t], maxVisits=args.visits)
            if want_policy:
                q["includePolicy"] = True
            buf.append(q)
        buf_ids.append(gid)
        ngames += 1
        if len(buf_ids) >= args.chunk:
            flush()
            el = time.time() - t0
            rate = total_r / el if el > 0 else 0
            print(f"  games={ngames} q={total_q} r={total_r} {rate:.0f} pos/s "
                  f"{el/60:.1f} min", flush=True)
    flush()
    el = time.time() - t0
    print(f"DONE games={ngames} q={total_q} r={total_r} in {el/60:.1f} min "
          f"({total_r/max(el,1):.0f} pos/s)")


if __name__ == "__main__":
    main()
