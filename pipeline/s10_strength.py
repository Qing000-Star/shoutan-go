# -*- coding: utf-8 -*-
"""强度标定：三档 visits 下，引擎首选与人类着法的重合率。

这不是 Elo。它衡量的是"同样的局面，AI 会不会下出人类下的那手"，
用来给界面上的 业余/中等/职业 三档一个可核对的量级，
而不是宣称某个段位。

用法： python pipeline/s10_strength.py [--games 30] [--tiers 200,800,2400]
产物： _work/strength.json
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import s6_annotate as s6  # noqa: E402

WORK = s6.WORK


def sample_games(n_games, stride=61):
    """从清洗后的对局里等距取样，跳过同一节的重复局面。"""
    mv = s6.load_moves()
    picked, seen = [], 0
    for g in s6.iter_games(0):
        seen += 1
        if seen % stride:
            continue
        gid = g["id"]
        mvs = s6.split_mv(mv.get(gid, ""))
        gtp = [s6.sgf_to_gtp(c) for _, c in mvs]
        if len(gtp) < 80 or any(p is None for p in gtp):
            continue
        picked.append((g, mvs, gtp))
        if len(picked) >= n_games:
            break
    return picked


def turns_for(n):
    """每局取 3 个位置：布局、中盘、后半盘，避开最后 10 手。"""
    return [int(n * 0.12), int(n * 0.45), int(n * 0.72)]


def build(picked, tiers):
    qs, meta = [], {}
    for g, mvs, gtp in picked:
        gid = g["id"]
        komi = g.get("komi") if g.get("komi") is not None else 7.5
        for t in turns_for(len(mvs)):
            if t <= 0 or t >= len(mvs) - 10:
                continue
            human = gtp[t]
            for v in tiers:
                qid = f"{gid}|{t}|{v}"
                qs.append(dict(id=qid,
                               moves=[[mvs[i][0], gtp[i]] for i in range(t)],
                               rules="chinese", komi=komi,
                               boardXSize=19, boardYSize=19,
                               analyzeTurns=[t], maxVisits=v))
                meta[qid] = dict(gid=gid, t=t, v=v, human=human,
                                 black=g.get("black"), white=g.get("white"),
                                 year=g.get("year"))
    return qs, meta


def run_engine(qs):
    """一次性喂给 katago analysis，按 id 收集 moveInfos。"""
    payload = "\n".join(json.dumps(q, ensure_ascii=False) for q in qs) + "\n"
    t0 = time.time()
    p = subprocess.run([s6.KATAGO, "analysis", "-model", s6.MODEL, "-config", s6.CFG],
                       input=payload, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    dt = time.time() - t0
    out = {}
    for line in p.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" in r and "moveInfos" in r:
            out[r["id"]] = r["moveInfos"]
    if not out:
        sys.stderr.write(p.stderr[-800:])
    return out, dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=30)
    ap.add_argument("--tiers", default="200,800,2400")
    a = ap.parse_args()
    tiers = [int(x) for x in a.tiers.split(",")]

    picked = sample_games(a.games)
    qs, meta = build(picked, tiers)
    print(f"games={len(picked)} queries={len(qs)} tiers={tiers}")

    res, dt = run_engine(qs)
    print(f"engine done {len(res)}/{len(qs)} in {dt/60:.1f} min")

    rows = []
    for v in tiers:
        n = h1 = h3 = 0
        for qid, m in meta.items():
            if m["v"] != v or qid not in res:
                continue
            mi = res[qid]
            if not mi:
                continue
            n += 1
            moves = [x["move"] for x in mi[:3]]
            if moves and moves[0] == m["human"]:
                h1 += 1
            if m["human"] in moves:
                h3 += 1
        rows.append(dict(visits=v, n=n,
                         hit1=round(h1 / n, 4) if n else None,
                         hit3=round(h3 / n, 4) if n else None))
        print(f"  V={v:<5} n={n:<4} hit1={h1/n:.4f} hit3={h3/n:.4f}")

    doc = dict(
        note=("同局面下引擎首选与人类实战着法的重合率。用于给三档强度一个可核对的量级，"
              "不是 Elo，也不能换算段位；命中率随局面复杂度波动很大。"),
        sample=dict(games=len(picked), positions=len(meta) // len(tiers),
                    stride=61, year_min=2010),
        engine=dict(name="KataGo v1.15.3", model="b18c384nbt-s9996604416",
                    cfg="analysis_s1.cfg"),
        rows=rows,
        elapsed_min=round(dt / 60, 2),
    )
    out = os.path.join(WORK, "strength.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
