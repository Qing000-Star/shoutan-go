#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E5：多人共享风格头 + 棋手身份向量（player embedding）

问题：多位棋手的棋局合在一起训练一支"风格头"，把"这是谁"作为 6 维 one-hot
一起喂进去，会不会比不带身份的训练更懂每个人？这正是产品里"一个模型服务
所有棋手"的可扩展形态。

三组对照（同一批留出局面，5 折按局）：
  base      KataGo V=1 策略原样
  generic   [log p, legal] 训练的风格头（六人合训、无身份）
  embed     [log p, legal, onehot(6)] 训练的风格头（六人合训、有身份）
若 embed > generic，说明"身份"这个条件本身带来增量，且不必给每人单独存一份模型。
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import p11_sft_np as core  # noqa: E402

OUT = os.path.join(WORK, "e5_embed.json")
PLAYERS = ["Park Jungwhan", "Ke Jie", "Shi Yue", "Lee Sedol", "Iyama Yuuta", "Gu Li"]
FOLDS = 5
core.D_HID = 128


def main():
    pols, tgts, pids, gkeys, plies = [], [], [], [], []
    keep = []
    for pi, p in enumerate(PLAYERS):
        path = os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz")
        if not os.path.exists(path):
            continue
        d = np.load(path)
        keep.append(p)
        pols.append(d["pol"])
        tgts.append(d["tgt"].astype(np.int32))
        plies.append(d["ply"].astype(np.int32))
        pids.append(np.full(len(d["tgt"]), pi, np.int32))
        gkeys.append(d["gidx"].astype(np.int64) * 100 + pi)
    pol = np.concatenate(pols)
    y = np.concatenate(tgts)
    pid = np.concatenate(pids)
    gkey = np.concatenate(gkeys)
    ply = np.concatenate(plies)
    C = len(keep)
    print(f"players {keep}  positions {len(y)}  games {len(set(gkey.tolist()))}", flush=True)

    d = dict(pol=pol)
    X, legal, logp = core.feats(d)
    onehot = np.zeros((len(y), C), np.float32)
    onehot[np.arange(len(y)), pid] = 1.0
    Xe = np.concatenate([X, onehot], axis=1)
    print("X", X.shape, "Xe", Xe.shape, flush=True)

    games = np.array(sorted(set(gkey.tolist())))
    rng = np.random.default_rng(3)
    rng.shuffle(games)
    fold_of = {g: i % FOLDS for i, g in enumerate(games)}
    fold = np.array([fold_of[x] for x in gkey.tolist()], np.int32)

    res = {p: dict(base=[], generic=[], embed=[]) for p in keep}
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        hg = core.train_head(X[tr], y[tr], legal[tr], epochs=6, seed=0, verbose=False)
        he = core.train_head(Xe[tr], y[tr], legal[tr], epochs=6, seed=0, verbose=False)
        Lg = core.masked(hg.forward(X[te])[0], legal[te])
        Le = core.masked(he.forward(Xe[te])[0], legal[te])
        Lb = core.masked(logp[te].copy(), legal[te])
        for pi, p in enumerate(keep):
            m = pid[te] == pi
            if m.sum() < 100:
                continue
            rr = {}
            for nm, L in (("base", Lb), ("generic", Lg), ("embed", Le)):
                rr[nm] = core.evaluate(L[m], y[te][m], legal[te][m])["hit1"]
            for nm in rr:
                res[p][nm].append(rr[nm])
        print(f"  fold {k+1}/{FOLDS}", flush=True)

    out = dict(meta=dict(players=keep, folds=FOLDS, n_pos=int(len(y)),
                         input="logp+legal(+onehot player)"),
               per_player={p: {k: round(float(np.mean(v)), 4) for k, v in r.items()}
                           for p, r in res.items()})
    for p in keep:
        b, g, e = out["per_player"][p].values()
        out["per_player"][p]["embed_minus_generic"] = round(e - g, 4)
        out["per_player"][p]["generic_minus_base"] = round(g - b, 4)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"\n{'player':16s} {'base':>7s} {'generic':>8s} {'embed':>7s} {'g-base':>8s} {'e-g':>7s}")
    for p in keep:
        r = out["per_player"][p]
        print(f"{p:16s} {r['base']*100:6.2f}% {r['generic']*100:7.2f}% {r['embed']*100:6.2f}% "
              f"{r['generic_minus_base']*100:+7.2f}pp {r['embed_minus_generic']*100:+6.2f}pp")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
