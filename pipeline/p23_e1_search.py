#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E1 升级：同一批局面，强搜索下的"人类吻合度"

旧版（W2）：V=1 策略下算的人类吻合度，容易被"棋力太弱"污染。
新版：从 `_work/sft/<player>.npz` 里取**同一批局面的同一批手数**，
逐手问 KataGo V=64 的完整策略，与 V=1 的做配对比较。

同时记录：首选命中率、前三/前五命中率、平均名次、策略熵。
产出 `_work/e1_search/<player>.npz`（pol64, tgt, ply, v1_hit, ...）。
"""
import argparse
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(ROOT, "_work")
sys.path.insert(0, HERE)
from s6_annotate import sgf_to_gtp, split_mv, load_moves, KATAGO, MODEL, CFG  # noqa: E402

OUTDIR = os.path.join(WORK, "e1_search")
PLAYERS = ["Park Jungwhan", "Ke Jie", "Shi Yue", "Lee Sedol", "Iyama Yuuta", "Gu Li"]


def idx_of(gtp, size=19):
    if not gtp or gtp == "pass":
        return 361
    col = "ABCDEFGHJKLMNOPQRST"
    return (size - int(gtp[1:])) * size + col.index(gtp[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", default="")
    ap.add_argument("--visits", type=int, default=64)
    ap.add_argument("--per-player", type=int, default=800)
    ap.add_argument("--chunk", type=int, default=400)
    ap.add_argument("--cfg", default=os.path.join(ROOT, "engine", "analysis_sft.cfg"))
    args = ap.parse_args()
    os.makedirs(OUTDIR, exist_ok=True)

    mv = load_moves()
    players = [args.player] if args.player else PLAYERS
    for p in players:
        src = os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz")
        if not os.path.exists(src):
            print(f"skip {p}", flush=True)
            continue
        d = np.load(src, allow_pickle=True)
        pol1, tgt, ply, gidx, ids = d["pol"], d["tgt"], d["ply"], d["gidx"], d["ids"]
        # 每个 (game, ply) 一条；在每个玩家内部跨局均匀抽
        idxs = list(range(len(tgt)))
        rng = np.random.default_rng(2026)
        rng.shuffle(idxs)
        pick = sorted(idxs[:args.per_player])

        # 重建每局棋谱
        seq_cache = {}
        buf, meta = [], []
        res = {}
        qpath = os.path.join(WORK, "q_e1.txt")
        rpath = os.path.join(WORK, "q_e1.out")

        def flush():
            if not buf:
                return
            with open(qpath, "w", encoding="utf-8") as f:
                for q in buf:
                    f.write(json.dumps(q) + "\n")
            with open(qpath, encoding="utf-8") as qf, \
                 open(rpath, "w", encoding="utf-8") as rf:
                pr = subprocess.run([KATAGO, "analysis", "-model", MODEL, "-config", args.cfg],
                                    stdin=qf, stdout=rf, stderr=subprocess.DEVNULL)
            if pr.returncode != 0:
                sys.exit(f"!! katago exit {pr.returncode}")
            got = {}
            for line in open(rpath, encoding="utf-8"):
                if not line.startswith("{"):
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                pol = r.get("policy")
                if pol and len(pol) == 362:
                    got[r["id"]] = pol
            for q, m in zip(buf, meta):
                res[q["id"]] = got.get(q["id"])
            buf.clear()
            meta.clear()

        t0 = time.time()
        for n_done, i in enumerate(pick):
            gid = str(ids[gidx[i]])
            gtp = seq_cache.get(gid)
            if gtp is None:
                mvs = split_mv(mv.get(gid, ""))
                gtp = [sgf_to_gtp(c) for _, c in mvs]
                if any(g is None for g in gtp):
                    gtp = []
                seq_cache[gid] = gtp
            t = int(ply[i])
            if not gtp or t >= len(gtp):
                continue
            q = dict(id=f"{gid}:{t}", moves=[[("B" if j % 2 == 0 else "W"), gtp[j]]
                                            for j in range(t)],
                     rules="chinese", komi=7.5, boardXSize=19, boardYSize=19,
                     analyzeTurns=[t], maxVisits=args.visits, includePolicy=True)
            buf.append(q)
            meta.append((gid, t, int(tgt[i])))
            if len(buf) >= args.chunk:
                flush()
                el = time.time() - t0
                print(f"  {p} {n_done+1}/{len(pick)} {len(res)/max(el,1):.2f} pos/s "
                      f"{el/60:.1f} min", flush=True)
        flush()

        pol64, tg, pl, v1r, v64r, ok = [], [], [], [], [], []
        for i in pick:
            gid = str(ids[gidx[i]])
            key = f"{gid}:{int(ply[i])}"
            p64 = res.get(key)
            if p64 is None:
                continue
            row1 = pol1[i].astype(np.float32)
            t = int(tgt[i])
            if row1[t] <= 0:
                continue
            pol64.append(np.asarray(p64, dtype=np.float16))
            tg.append(t)
            pl.append(int(ply[i]))
            r1 = (np.argsort(-row1)[:362] == t)
            r64 = (np.argsort(-np.asarray(p64))[:362] == t)
            v1r.append(int(np.argmax(r1)) + 1)
            v64r.append(int(np.argmax(r64)) + 1)
            ok.append(1)
        if not pol64:
            print(f"{p}: no data", flush=True)
            continue
        out = os.path.join(OUTDIR, p.replace(" ", "_") + ".npz")
        np.savez_compressed(out, pol=pol64, tgt=np.asarray(tg, np.int16),
                            ply=np.asarray(pl, np.int16),
                            rank1=np.asarray(v1r, np.int16),
                            rank64=np.asarray(v64r, np.int16))
        r1 = np.asarray(v1r)
        r64 = np.asarray(v64r)
        print(f"{p}: n={len(r1)}  V1 hit1 {np.mean(r1==1)*100:5.2f}%  "
              f"V64 hit1 {np.mean(r64==1)*100:5.2f}%  "
              f"V1 rank {r1.mean():.2f}  V64 rank {r64.mean():.2f}", flush=True)


if __name__ == "__main__":
    main()
