#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SFT 试点 · 变体 C：给头加上"策略场的空间上下文"

动机（W5 §6）：原头的输入只有 362 维策略，看不到任何空间结构，
只能做全局重标定。这里把策略本身当作一张 19×19 的场，补三个通道：
3×3 均值、5×5 均值、5×5 最大值。头仍然看不到棋子，但能看到
"这个点周围，AI 认为好不好"——用来检验"缺少空间上下文"是不是上限的主因。

参数量对齐：隐层降到 128，使总参数量与原版（724→256，27.9 万）相当。
"""
import json
import os
import time

import numpy as np

import p11_sft_np as M

OUT = os.path.join(M.WORK, "sft_head_cv_ctx.json")
PAD = -18.4


def _win(a, k, reduce="mean"):
    """a: (N,19,19)。返回同形状的 k×k 窗口聚合。"""
    pad = k // 2
    p = np.pad(a, ((0, 0), (pad, pad), (pad, pad)), constant_values=PAD)
    if reduce == "mean":
        out = np.zeros_like(a)
        for dy in range(k):
            for dx in range(k):
                out += p[:, dy:dy + 19, dx:dx + 19]
        return out / (k * k)
    out = np.full_like(a, PAD)
    for dy in range(k):
        for dx in range(k):
            np.maximum(out, p[:, dy:dy + 19, dx:dx + 19], out=out)
    return out


def feats_ctx(d, idx=None):
    _, legal, logp = M.feats(d, idx)
    lp = logp[:, :361].reshape(-1, 19, 19)
    c3 = _win(lp, 3, "mean")
    c5 = _win(lp, 5, "mean")
    m5 = _win(lp, 5, "max")
    ch = np.concatenate([c3.reshape(-1, 361), c5.reshape(-1, 361),
                         m5.reshape(-1, 361)], axis=1)
    # pass 的三个补充通道用 0 占位
    ch = np.concatenate([ch, np.zeros((len(ch), 3), np.float32)], axis=1)
    return np.concatenate([logp, legal, ch], axis=1), legal, logp


def fold_of(gidx, k=5, seed=3):
    games = np.unique(gidx).copy()
    rng = np.random.default_rng(seed)
    rng.shuffle(games)
    fmap = {int(g): i % k for i, g in enumerate(games)}
    return np.array([fmap[int(g)] for g in gidx])


def main(tag_player="Lee_Sedol", dh=128):
    t0 = time.time()
    M.D_HID = dh
    per = M.load(tag_player)
    pop = M.load("population")
    Xp, Lp, logp = feats_ctx(per)
    Xq, Lq, logq = feats_ctx(pop)
    yp = per["tgt"].astype(np.int64)
    yq = pop["tgt"].astype(np.int64)
    print(f"features {Xp.shape[1]} dims, hidden {dh}, "
          f"params ≈ {Xp.shape[1]*dh + dh + dh*362 + 362:,}", flush=True)

    fp = fold_of(per["gidx"])
    fq = fold_of(pop["gidx"])
    rank = {k: np.zeros(len(yp), np.float32) for k in ("base", "personal", "pop")}
    rank_q = {k: np.zeros(len(yq), np.float32) for k in rank}

    for f in range(5):
        tr, te = fp != f, fp == f
        tq, eq = fq != f, fq == f
        gtr = np.unique(per["gidx"][tr]).copy()
        np.random.default_rng(100 + f).shuffle(gtr)
        vg = set(gtr[:max(1, int(len(gtr) * 0.1))].tolist())
        vmask = np.array([int(g) in vg for g in per["gidx"]])
        h_p = M.train_head(Xp[tr & ~vmask], yp[tr & ~vmask], Lp[tr & ~vmask],
                           Xv=Xp[tr & vmask], yv=yp[tr & vmask], Lv=Lp[tr & vmask],
                           epochs=16, verbose=False)
        gq = np.unique(pop["gidx"][tq]).copy()
        np.random.default_rng(200 + f).shuffle(gq)
        vgq = set(gq[:max(1, int(len(gq) * 0.1))].tolist())
        vmq = np.array([int(g) in vgq for g in pop["gidx"]])
        h_q = M.train_head(Xq[tq & ~vmq], yq[tq & ~vmq], Lq[tq & ~vmq],
                           Xv=Xq[tq & vmq], yv=yq[tq & vmq], Lv=Lq[tq & vmq],
                           epochs=16, verbose=False)

        rank["base"][te] = M.ranks_of(logp[te], yp[te])
        rank["personal"][te] = M.ranks_of(M.masked(h_p.forward(Xp[te])[0], Lp[te]), yp[te])
        rank["pop"][te] = M.ranks_of(M.masked(h_q.forward(Xp[te])[0], Lp[te]), yp[te])
        rank_q["base"][eq] = M.ranks_of(logq[eq], yq[eq])
        rank_q["personal"][eq] = M.ranks_of(M.masked(h_p.forward(Xq[eq])[0], Lq[eq]), yq[eq])
        rank_q["pop"][eq] = M.ranks_of(M.masked(h_q.forward(Xq[eq])[0], Lq[eq]), yq[eq])
        print(f"  fold {f+1}/5 done ({time.time()-t0:.0f}s)", flush=True)

    def summ(rank, y):
        return dict(
            n=int(len(y)),
            hit1={k: round(float((rank[k] <= 1).mean()), 5) for k in rank},
            personal_vs_base=M.paired(rank["personal"], rank["base"]),
            pop_vs_base=M.paired(rank["pop"], rank["base"]),
            personal_vs_pop=M.paired(rank["personal"], rank["pop"]),
        )

    out = dict(meta=dict(player=tag_player, dim=int(Xp.shape[1]), hid=dh,
                         seconds=round(time.time() - t0, 1)),
               LS=summ(rank, yp), POP=summ(rank_q, yq))
    print(f"\n[{tag_player}] n={out['LS']['n']}")
    for k in ("base", "personal", "pop"):
        print(f"  {k:9s} hit1 {out['LS']['hit1'][k]*100:.2f}%")
    for k in ("personal_vs_base", "pop_vs_base", "personal_vs_pop"):
        q = out["LS"][k]
        print(f"  {k:18s} {q['delta']*100:+6.2f}pp  se {q['se']*100:.2f}  z {q['z']}")
    print(f"\n[对称检验] n={out['POP']['n']}")
    for k in ("personal_vs_base", "pop_vs_base", "personal_vs_pop"):
        q = out["POP"][k]
        print(f"  {k:18s} {q['delta']*100:+6.2f}pp  se {q['se']*100:.2f}  z {q['z']}")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
