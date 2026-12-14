#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E4：一手棋里有多少身份信息（棋手辨识实验 · 朴素贝叶斯版）

问法：只看"他下在哪儿"（不看局面、不看先后手），能不能认出这是谁下的？
  6 分类，随机猜 = 1/6 ≈ 16.7%。

特征取"分区"而非 361 个交叉点：线位（1–10）× 象限（4）= 40 个格子，另加手数桶。
用带拉普拉斯的朴素贝叶斯（计数式，无优化过程，不受学习率影响），
按局 5 折，报整体与分手数准确率，并给出各特征的"身份区分度"。
"""
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "e4_identity.json")  # 由 main() 按格数改名

ORDER = ["Park Jungwhan", "Ke Jie", "Shi Yue", "Lee Sedol", "Iyama Yuuta", "Gu Li"]
FOLDS = 5
BUCKETS = [(0, 40), (40, 80), (80, 120), (120, 160), (160, 200), (200, 400)]
ALPHA = 1.0


def load():
    Ps, T, PL, G = [], [], [], []
    players = [p for p in ORDER
               if os.path.exists(os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz"))]
    for pi, p in enumerate(players):
        d = np.load(os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz"))
        tgt, ply, ids, gidx = d["tgt"], d["ply"], d["ids"], d["gidx"]
        Ps.append(np.full(len(tgt), pi, np.int32))
        T.append(tgt.astype(np.int32))
        PL.append(ply.astype(np.int32))
        G.append(np.array([str(ids[int(k)]) for k in gidx]))
    return players, (np.concatenate(Ps), np.concatenate(T),
                     np.concatenate(PL), np.concatenate(G))


def cells(T, PL):
    x, y = T % 19, T // 19
    line = np.clip(np.minimum(np.minimum(x, 18 - x), np.minimum(y, 18 - y)), 0, 9)
    quad = (x > 9).astype(np.int32) * 2 + (y > 9).astype(np.int32)
    cell = line * 4 + quad
    pb = np.zeros(len(T), np.int32)
    for i, (a, b) in enumerate(BUCKETS):
        pb[(PL >= a) & (PL < b)] = i
    return cell, pb


def nb_fit(cell, pb, y, C, NC=40):
    nc = np.zeros((C, NC)) + ALPHA
    npb = np.zeros((C, len(BUCKETS))) + ALPHA
    prior = np.zeros(C)
    for c in range(C):
        m = y == c
        prior[c] = m.sum()
        np.add.at(nc[c], cell[m], 1.0)
        np.add.at(npb[c], pb[m], 1.0)
    nc /= nc.sum(1, keepdims=True)
    npb /= npb.sum(1, keepdims=True)
    return np.log(np.maximum(nc, 1e-12)), np.log(np.maximum(npb, 1e-12)), np.log(prior + 1.0)


def main():
    players, (P, T, PL, G) = load()
    C = len(players)
    ok = T < 361
    P, T, PL, G = P[ok], T[ok], PL[ok], G[ok]
    import sys as _s
    NC = 361 if "--exact" in _s.argv else 40
    cell, pb = cells(T, PL)
    if NC == 361:
        cell = T.copy()
    n = len(T)
    print(f"players {players}  positions {n}  games {len(set(G.tolist()))}", flush=True)

    games = np.array(sorted(set(G.tolist())))
    rng = np.random.default_rng(11)
    rng.shuffle(games)
    fold_of = {g: i % FOLDS for i, g in enumerate(games.tolist())}
    fold = np.array([fold_of[g] for g in G.tolist()], np.int32)

    accs, bals = [], []
    per_bucket = {f"{a}-{b}": [] for a, b in BUCKETS}
    conf = np.zeros((C, C), np.int64)
    for k in range(FOLDS):
        tr, te = fold != k, fold == k
        lc, lp, lpi = nb_fit(cell[tr], pb[tr], P[tr], C, NC=NC)
        S = lc[:, cell[te]].T + lp[:, pb[te]].T + lpi
        pred = S.argmax(1)
        accs.append(float((pred == P[te]).mean()))
        # 平衡准确率：去掉"谁下得多"的先验，只看几何本身
        Sp = lc[:, cell[te]].T + lp[:, pb[te]].T
        pp = Sp.argmax(1)
        for c in range(C):
            m = P[te] == c
            if m.sum():
                bals.append(float((pp[m] == c).mean()))
        for i, p in zip(np.where(te)[0], pred):
            conf[P[i], p] += 1
        lte, yte = PL[te], P[te]
        for a, b in BUCKETS:
            m = (lte >= a) & (lte < b)
            if m.sum() > 50:
                per_bucket[f"{a}-{b}"].append(float((pred[m] == yte[m]).mean()))
        print(f"  fold {k+1}/{FOLDS} acc {np.mean(accs)*100:.1f}%", flush=True)

    global OUT
    OUT = os.path.join(WORK, "e4_identity_%d.json" % NC)
    # 身份区分度：每个特征对"是谁"的互信息（bit）
    def mi(a, b, ka, kb):
        tab = np.zeros((ka, kb))
        np.add.at(tab, (a, b), 1.0)
        pxy = tab / tab.sum()
        px, py = pxy.sum(1, keepdims=True), pxy.sum(0, keepdims=True)
        m = pxy > 0
        return float((pxy[m] * np.log2(pxy[m] / (px @ py)[m])).sum())

    mi_cell = mi(cell, P, NC, C)
    mi_pb = mi(pb, P, len(BUCKETS), C)
    mi_cell_pb = mi(cell[PL < 50], P[PL < 50], NC, C)

    out = dict(
        meta=dict(players=players, n_pos=int(n), folds=FOLDS,
                  chance=round(1.0 / C, 4), cells=NC,
                  model="naive Bayes on cell + ply bucket"),
        accuracy=round(float(np.mean(accs)), 4),
        balanced_accuracy=round(float(np.mean(bals)), 4),
        per_bucket={k: round(float(np.mean(v)), 4) for k, v in per_bucket.items() if v},
        mutual_information_bits=dict(cells=round(mi_cell, 4),
                                     ply_bucket=round(mi_pb, 4),
                                     cells_opening=round(mi_cell_pb, 4),
                                     uniform_chance=round(float(np.log2(C)), 4)),
        confusion=conf.tolist(),
    )
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"\n整体辨识准确率 {np.mean(accs)*100:.2f}%  (随机 {100/C:.2f}%)；"
          f"去先验后 {np.mean(bals)*100:.2f}%")
    for k, v in out["per_bucket"].items():
        print(f"  {k:8s} {v*100:6.2f}%")
    print(f"互信息：格子 40 项 {mi_cell:.3f} bit；手数桶 {mi_pb:.3f} bit；"
          f"随机上限 {np.log2(C):.2f} bit")
    print("混淆矩阵（行=真实，列=预测）：")
    for i, p in enumerate(players):
        print(f"{p[:6]:>7s} " + " ".join(f"{conf[i,j]:7d}" for j in range(C)))
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
