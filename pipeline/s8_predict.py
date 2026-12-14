"""S8: style-conditioned next-move prediction for one player on a live position.

    python s8_predict.py --player 申真谞 --moves "Q16 D4 Q3" --top 5

One V=1 policy query (~5 ms) to KataGo b18, then the player's own rank / corner /
distance preferences (from S7) re-weight the 361-way policy.  Nothing is
"the player himself playing" -- it is a statistical reshaping of the network
policy by measured behavioural ratios, and every number is printed.
"""
import os, sys, json, subprocess, argparse, math

import os as _os
_BASE = _os.environ.get("SHOUTAN_ROOT") or _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ROOT = _BASE
WORK = os.path.join(ROOT, "_work")
ENG = os.path.join(ROOT, "engine")
KATAGO = os.path.join(ENG, "katago.exe")
MODEL = os.path.join(ENG, "b18c384.bin.gz")
CFG = os.path.join(ENG, "analysis_s1.cfg")
COLS = "ABCDEFGHJKLMNOPQRST"

BUCKETS = [(1, 1), (2, 2), (3, 3), (4, 5), (6, 10), (11, 20), (21, 10 ** 9)]
LABELS = ["1", "2", "3", "4-5", "6-10", "11-20", "21+"]


def gtp_xy(m):
    if not m or m == "pass" or m[0] not in COLS:
        return None
    return COLS.index(m[0]), 19 - int(m[1:])


def idx_to_gtp(i):
    if i >= 361:
        return "pass"
    return COLS[i % 19] + str(19 - i // 19)


def bucket_of(rank):
    for i, (lo, hi) in enumerate(BUCKETS):
        if lo <= rank <= hi:
            return i
    return len(BUCKETS) - 1


def query_policy(moves, komi=7.5):
    q = dict(id="live", moves=[["B" if i % 2 == 0 else "W", m] for i, m in enumerate(moves)],
             rules="chinese", komi=komi, boardXSize=19, boardYSize=19,
             analyzeTurns=[len(moves)], maxVisits=1, includePolicy=True)
    p = subprocess.run([KATAGO, "analysis", "-model", MODEL, "-config", CFG],
                       input=json.dumps(q) + "\n", capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            r = json.loads(line)
            if r.get("policy"):
                return r["policy"], r.get("rootInfo", {})
    raise RuntimeError("no policy returned: " + p.stdout[-400:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", required=True)
    ap.add_argument("--moves", default="", help="space separated GTP moves, Black first")
    ap.add_argument("--komi", type=float, default=7.5)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--lam", type=float, default=1.0, help="rank reweight strength")
    args = ap.parse_args()

    feats = json.load(open(os.path.join(WORK, "style_feats.json"), encoding="utf-8"))
    if args.player not in feats:
        cand = [p for p in feats if args.player in p or p in args.player]
        sys.exit(f"未收录 {args.player}；相近：{cand[:5]}")
    me = feats[args.player]

    # global consensus histogram (all players pooled) as the denominator
    glob = [0] * len(LABELS)
    for s in feats.values():
        for i, lab in enumerate(LABELS):
            glob[i] += s["hist"].get(lab, 0)
    gt = sum(glob) or 1
    gnorm = [g / gt for g in glob]
    mine = [me["hist"].get(lab, 0) for lab in LABELS]
    mt = sum(mine) or 1
    mnorm = [x / mt for x in mine]

    moves = args.moves.split()
    pol, root = query_policy(moves, args.komi)
    cand = [(idx_to_gtp(i), pol[i]) for i in range(min(361, len(pol)))]
    cand.sort(key=lambda z: -z[1])
    rank = {m: k + 1 for k, (m, _) in enumerate(cand)}

    prev = gtp_xy(moves[-1]) if moves else None
    t = len(moves) + 1
    scored = []
    for m, prior in cand[:40]:
        k = rank[m]
        ratio = ((mnorm[bucket_of(k)] + 1e-4) / (gnorm[bucket_of(k)] + 1e-4))
        w = prior * (ratio ** args.lam)
        if t <= 6 and prev:
            xy = gtp_xy(m)
            if xy:
                cr = ("左" if xy[0] < 9 else "右") + ("上" if xy[1] < 9 else "下")
                pref = me["open4"].get(cr, 0.0)
                w *= (1.0 + 0.8 * pref)
        scored.append((m, w, prior, k, ratio))
    scored.sort(key=lambda z: -z[1])
    tot = sum(s[1] for s in scored) or 1

    out = dict(player=args.player, position=moves, move_number=t,
               model="KataGo b18c384nbt s9996604416, V=1 policy",
               note="统计风格模拟，非棋手本人",
               candidates=[dict(move=m, p=round(w / tot, 3), raw_policy=round(pr, 4),
                                policy_rank=k, style_ratio=round(r, 2))
                           for m, w, pr, k, r in scored[:args.top]])
    print(json.dumps(out, ensure_ascii=False, indent=1))

    top = out["candidates"]
    print(f"\n【{args.player} 风格模拟｜第 {t} 手】")
    for c in top:
        print(f"  {c['move']:>4}  权重 {c['p']:.1%}  先验 {c['raw_policy']:.1%}  "
              f"AI排名 {c['policy_rank']}  风格倍数 ×{c['style_ratio']}")
    b0 = bucket_of(top[0]["policy_rank"])
    print(f"\n依据：{args.player} 在 AI 排名 {LABELS[b0]} 区间的落子占比 {mnorm[b0]:.1%}，"
          f"全体棋手为 {gnorm[b0]:.1%}（{me['n_games']} 局 / {me['n_pos']} 个局面样本）。")


if __name__ == "__main__":
    main()
