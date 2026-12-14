#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SFT 试点 · 5 折交叉验证（把全部 628 局都用上，提高检验功效）

对每一位棋手做 5 折：
  personal 头 = 在本人其余 4 折上训练，预测本人留出折
  pop 头      = 在其它棋手对应 4 折上训练，预测本人留出折
把 5 折的预测拼起来，得到 30k 个"同一局面、两个头"的配对比较。
"""
import json
import os
import sys
import time

import numpy as np

import p11_sft_np as M

TAG = sys.argv[1] if len(sys.argv) > 1 else "Lee_Sedol"
OUT = os.path.join(M.WORK, "sft_head_cv_" + TAG + ".json")


def fold_of(gidx, k=5, seed=3):
    games = np.unique(gidx).copy()
    rng = np.random.default_rng(seed)
    rng.shuffle(games)
    fmap = {int(g): i % k for i, g in enumerate(games)}
    return np.array([fmap[int(g)] for g in gidx])


def main():
    t0 = time.time()
    per = M.load(TAG)
    pop = M.load("population")
    Xp, Lp, logp = M.feats(per)
    Xq, Lq, logq = M.feats(pop)
    yp = per["tgt"].astype(np.int64)
    yq = pop["tgt"].astype(np.int64)

    fp = fold_of(per["gidx"])
    fq = fold_of(pop["gidx"])

    K = 5
    rank = {  # 在本人留出折上的预测
        "base": np.zeros(len(yp), np.float32),
        "personal": np.zeros(len(yp), np.float32),
        "pop": np.zeros(len(yp), np.float32),
    }
    rank_q = {k: np.zeros(len(yq), np.float32) for k in rank}

    for f in range(K):
        tr, te = fp != f, fp == f
        tq, eq = fq != f, fq == f

        # 从训练折里留 10% 局做早停
        games_tr = np.unique(per["gidx"][tr]).copy()
        rng = np.random.default_rng(100 + f)
        rng.shuffle(games_tr)
        vg = set(games_tr[:max(1, int(len(games_tr) * 0.1))].tolist())
        vmask = np.array([int(g) in vg for g in per["gidx"]])

        vp = tr & vmask
        tp = tr & ~vmask
        h_p = M.train_head(Xp[tp], yp[tp], Lp[tp], Xv=Xp[vp], yv=yp[vp], Lv=Lp[vp],
                           epochs=16, verbose=False)

        games_q = np.unique(pop["gidx"][tq]).copy()
        rng = np.random.default_rng(200 + f)
        rng.shuffle(games_q)
        vgq = set(games_q[:max(1, int(len(games_q) * 0.1))].tolist())
        vmq = np.array([int(g) in vgq for g in pop["gidx"]])
        vp_q = tq & vmq
        tp_q = tq & ~vmq
        h_q = M.train_head(Xq[tp_q], yq[tp_q], Lq[tp_q], Xv=Xq[vp_q], yv=yq[vp_q], Lv=Lq[vp_q],
                           epochs=16, verbose=False)

        # 在本人留出折上评
        rank["base"][te] = M.ranks_of(logp[te], yp[te])
        rank["personal"][te] = M.ranks_of(M.masked(h_p.forward(Xp[te])[0], Lp[te]), yp[te])
        rank["pop"][te] = M.ranks_of(M.masked(h_q.forward(Xp[te])[0], Lp[te]), yp[te])

        # 在他人留出折上评（对称检验）
        rank_q["base"][eq] = M.ranks_of(logq[eq], yq[eq])
        rank_q["personal"][eq] = M.ranks_of(M.masked(h_p.forward(Xq[eq])[0], Lq[eq]), yq[eq])
        rank_q["pop"][eq] = M.ranks_of(M.masked(h_q.forward(Xq[eq])[0], Lq[eq]), yq[eq])
        print(f"  fold {f+1}/{K} done  ({time.time()-t0:.0f}s)", flush=True)

    def summarize(rank, y, tag):
        out = {"n": int(len(y))}
        for k in ("base", "personal", "pop"):
            r = rank[k]
            out[k] = dict(hit1=float((r <= 1).mean()), hit3=float((r <= 3).mean()),
                          hit10=float((r <= 10).mean()),
                          mean_rank=float(np.minimum(r, 30).mean()))
        out["personal_vs_base"] = M.paired(rank["personal"], rank["base"])
        out["pop_vs_base"] = M.paired(rank["pop"], rank["base"])
        out["personal_vs_pop"] = M.paired(rank["personal"], rank["pop"],
                                          "personal", "pop")
        return out

    ls = summarize(rank, yp, "LS")
    pq = summarize(rank_q, yq, "POP")

    print("\n===== 5 折交叉验证 =====")
    for name, s in ((f"{TAG} 本人留出", ls), ("其它棋手留出（对称检验）", pq)):
        print(f"\n{name}  n={s['n']}")
        for k in ("base", "personal", "pop"):
            m = s[k]
            print(f"  {k:9s} hit1 {m['hit1']*100:5.2f}%  hit3 {m['hit3']*100:5.2f}%  "
                  f"hit10 {m['hit10']*100:5.2f}%  rank {m['mean_rank']:.2f}")
        for k in ("personal_vs_base", "pop_vs_base", "personal_vs_pop"):
            q = s[k]
            print(f"  {k:20s} {q['delta']*100:+6.2f}pp  se {q['se']*100:.2f}  z {q['z']}")

    meta = dict(mode="numpy-5fold", player=TAG, seconds=round(time.time() - t0, 1))
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(dict(meta=meta, LS=ls, POP=pq), f, ensure_ascii=False, indent=2)
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
