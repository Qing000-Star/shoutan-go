#!/usr/bin/env python3
"""P0 · SFT 试点：为一位棋手导出场面上完整 362 维策略 + 人类着手。

产出 `_work/sft/<player>.npz`：
  pol   (N,362) float16   KataGo V=1 的完整策略（-1 表示不可下）
  tgt   (N,)    int16     人类实际着手的下标 (y*19+x)
  ply   (N,)    int16     第几手（0 起）
  side  (N,)    int8      1=黑 2=白（轮到谁）
  gidx  (N,)    int32     对局序号（用于按局切分训练/验证）
  ids   (G,)    对局编号
  moves (N,)    object?   不存，棋盘可用 games_clean 的着手重建

只用经 s2/s4 清洗后的 `_work/games_clean.jsonl`，同一口径。
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from s6_annotate import sgf_to_gtp, split_mv, load_moves, KATAGO, MODEL, CFG   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_work")
OUTDIR = os.path.join(WORK, "sft")


def idx_of(gtp, size=19):
    if not gtp or gtp == "pass":
        return 361
    col = "ABCDEFGHJKLMNOPQRST"
    x = col.index(gtp[0])
    y = size - int(gtp[1:])
    return y * size + x


def iter_population(sample, min_year=2010, lo=60, hi=400, exclude=("Lee Sedol",)):
    """按间隔取多样化的对局：同一位棋手最多 2 局，避免样本退化成某人的专集。"""
    path = os.path.join(WORK, "games_clean.jsonl")
    out, seen = [], {}
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if i % 3:            # 只看三分之一，跨年份、跨棋手
                continue
            g = json.loads(line)
            b, w = g.get("black"), g.get("white")
            if not b or not w or b in exclude or w in exclude:
                continue
            if (g.get("year") or 0) < min_year:
                continue
            n = g.get("moves") or 0
            if not (lo <= n <= hi) or g.get("komi") is None:
                continue
            if seen.get(b, 0) >= 2 or seen.get(w, 0) >= 2:
                continue
            seen[b] = seen.get(b, 0) + 1
            seen[w] = seen.get(w, 0) + 1
            out.append(g)
            if len(out) >= sample:
                break
    return out


def iter_clean(player, min_year=2010, lo=60, hi=400):
    path = os.path.join(WORK, "games_clean.jsonl")
    with open(path, encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            if player not in (g.get("black"), g.get("white")):
                continue
            y = g.get("year") or 0
            if y < min_year:
                continue
            n = g.get("moves") or 0
            if not (lo <= n <= hi):
                continue
            if g.get("komi") is None:
                continue
            yield g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", default="Lee Sedol")
    ap.add_argument("--mode", default="player", choices=["player", "population"])
    ap.add_argument("--sample", type=int, default=600)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--chunk", type=int, default=2000)
    ap.add_argument("--visits", type=int, default=1)
    ap.add_argument("--per-game", type=int, default=48, help="每局抽多少个局面（0=全部）")
    ap.add_argument("--cfg", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    os.makedirs(OUTDIR, exist_ok=True)
    global CFG
    if args.cfg:
        CFG = args.cfg
    tag = "population" if args.mode == "population" else args.player
    out = args.out or os.path.join(OUTDIR, tag.replace(" ", "_") + ".npz")
    mv = load_moves()

    games = []
    src = iter_population(args.sample) if args.mode == "population" else iter_clean(args.player)
    for g in src:
        mvs = split_mv(mv.get(g["id"], ""))
        if not mvs:
            continue
        gtp = [sgf_to_gtp(c) for _, c in mvs]
        if any(p is None for p in gtp):
            continue
        g = dict(g)
        g["_mvs"], g["_gtp"] = mvs, gtp
        games.append(g)
        if args.limit and len(games) >= args.limit:
            break

    tot = sum(len(g["_mvs"]) for g in games)
    print(f"mode={args.mode} tag={tag} games={len(games)} positions={tot} -> {out}", flush=True)

    qpath = os.path.join(WORK, "q_sft.txt")
    rpath = os.path.join(WORK, "q_sft.out")

    pol_parts, tgt_parts, ply_parts, side_parts, gidx_parts = [], [], [], [], []
    buf, buf_meta = [], []

    def flush():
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
        got = {}
        with open(rpath, encoding="utf-8") as rf:
            for line in rf:
                if not line.startswith("{"):
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                pol = r.get("policy")
                if not pol or len(pol) != 362:
                    continue
                got[r["id"]] = pol
        miss = 0
        for q, meta in zip(buf, buf_meta):
            pol = got.get(q["id"])
            if pol is None:
                miss += 1
                continue
            pol_parts.append(np.asarray(pol, dtype=np.float16))
            tgt_parts.append(meta[3])
            ply_parts.append(meta[1])
            side_parts.append(1 if meta[2] == "B" else 2)
            gidx_parts.append(meta[0])
        if miss:
            print(f"  !! missing {miss}/{len(buf)}", flush=True)
        buf.clear()
        buf_meta.clear()

    t0 = time.time()
    for gi, g in enumerate(games):
        mvs, gtp = g["_mvs"], g["_gtp"]
        komi = float(g.get("komi") or 7.5)
        n = len(mvs)
        turns = range(n) if args.per_game <= 0 else np.unique(
            np.linspace(0, n - 1, min(args.per_game, n)).astype(int)).tolist()
        for t in turns:
            color = mvs[t][0]
            q = dict(id=f"{g['id']}:{t}", moves=[[mvs[i][0], gtp[i]] for i in range(t)],
                     rules="chinese", komi=komi, boardXSize=19, boardYSize=19,
                     analyzeTurns=[t], maxVisits=args.visits, includePolicy=True)
            buf.append(q)
            buf_meta.append((gi, t, color, idx_of(gtp[t])))
            if len(buf) >= args.chunk:
                flush()
                el = time.time() - t0
                done = sum(len(x) for x in pol_parts)
                print(f"  g={gi+1}/{len(games)} pos={done} {done/max(el,1):.0f} pos/s "
                      f"{el/60:.1f} min", flush=True)
    flush()

    pol = np.stack(pol_parts) if pol_parts else np.zeros((0, 362), np.float16)
    np.savez_compressed(out, pol=pol, tgt=np.asarray(tgt_parts, np.int16),
                        ply=np.asarray(ply_parts, np.int16),
                        side=np.asarray(side_parts, np.int8),
                        gidx=np.asarray(gidx_parts, np.int32),
                        ids=np.asarray([g["id"] for g in games]),
                        year=np.asarray([g.get("year") or 0 for g in games], np.int16))
    el = time.time() - t0
    print(f"DONE {pol.shape[0]} positions from {len(games)} games in {el/60:.1f} min")


if __name__ == "__main__":
    main()
