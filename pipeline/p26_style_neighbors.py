#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P26：把 E2 的"可辨识度"落到产品上——每人一张风格分位表 + 最近邻。

E2 证明：棋风是稳定指纹（同库辨识 56 倍于随机）。
但那个实验只输出一个聚合数。产品要说"你的风格在这 376 人里排第几""谁最像你"，
就必须落成逐人的分位与邻接表，并且**带上这个建议本身的可复现性**：
换一半棋谱重算，最近邻还会是同一人吗？

产出 _work/style_neighbors.json：
  cohort       376 人（2010+、≥40 局、含贴目、60–400 手）
  features     13 个候选，其中 8 个按 E2 的分半信度加权参与距离
  percentiles  每人 × 每特征的分位（0–100）
  neighbors    每人最近 5 人（距离 × 分位区间）
  stability    最近邻在"换一半棋谱"后的重合率（top1 / top3）
"""
import json
import os
import time

import numpy as np

import sgfutil
import p20_e2_identifiability as e2

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "style_neighbors.json")
CACHE = os.path.join(WORK, "style_cohort_cache.npz")

FEATS = e2.FEATS                      # 13 项
# 只让信度够的特征参与"相似度"；信度取自 E2 的 Spearman-Brown
USE = ["contact", "star_first", "near", "tenuki", "line3", "corner_ent",
       "open_line3", "line4"]
MIN_GAMES = e2.MIN_GAMES


def build():
    if os.path.exists(CACHE):
        z = np.load(CACHE, allow_pickle=True)
        return z["X"], z["gids"], z["players"]
    t0 = time.time()
    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if (g.get("year") or 0) < 2010:
            continue
        if not (60 <= (g.get("moves") or 0) <= 400):
            continue
        games.append(g)
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    rows, gids = [], []
    for g in games:
        raw = mv.get(g["id"])
        if not raw:
            continue
        seq = []
        for i, (col, pq) in enumerate(sgfutil.split_mv(raw)):
            if len(pq) == 2:
                seq.append((ord(pq[0]) - 97, ord(pq[1]) - 97, i % 2))
        if len(seq) < 20:
            continue
        f = e2.feats(seq)
        if f is None:
            continue
        rows.append(f[:len(FEATS)])
        gids.append(g["id"])
    X = np.array(rows, np.float64)
    pos = {g: i for i, g in enumerate(gids)}
    by = {}
    for g in games:
        i = pos.get(g["id"])
        if i is None:
            continue
        for p in (g["black"], g["white"]):
            by.setdefault(p, []).append(i)
    players = sorted(p for p, ix in by.items() if len(ix) >= MIN_GAMES)
    np.savez_compressed(CACHE, X=X, gids=np.array(gids, object),
                        players=np.array(players, object))
    print(f"cached {X.shape} in {time.time()-t0:.0f}s", flush=True)
    return X, gids, players


def zscore(A):
    mu = np.nanmean(A, 0)
    sd = np.nanstd(A, 0)
    sd[sd == 0] = 1.0
    Z = (A - mu) / sd
    return np.where(np.isnan(Z), 0.0, Z)


def main():
    X, gids, players = build()
    # 按棋手聚合：从 games_clean 拿棋手→棋局
    pos = {g: i for i, g in enumerate(gids)}
    by = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        i = pos.get(g["id"])
        if i is None:
            continue
        for p in (g["black"], g["white"]):
            by.setdefault(p, []).append(i)
    P = [p for p in players if len(by.get(p, [])) >= MIN_GAMES]
    M = np.array([np.nanmean(X[by[p]], 0) for p in P])
    print(f"cohort {len(P)} players", flush=True)

    # 只取信度够的特征
    cols = [FEATS.index(f) for f in USE]
    sb = e2.spearman_brown if hasattr(e2, "spearman_brown") else None
    with open(os.path.join(WORK, "e2_identifiability.json"), encoding="utf-8") as f:
        sb = json.load(f)["spearman_brown"]
    w = np.array([sb[f] for f in USE], np.float64)
    Zc = zscore(M[:, cols])

    # 全库距离矩阵（376×376，很小）
    D = np.sqrt((w * (Zc[:, None, :] - Zc[None, :, :]) ** 2).sum(-1) / w.sum())
    np.fill_diagonal(D, np.inf)
    n = len(P)
    order = np.argsort(D, 1)

    # 分位：某人的特征值在全体中的百分位
    pct = np.zeros((n, len(USE)))
    for c in range(len(USE)):
        v = M[:, cols[c]]
        ok = ~np.isnan(v)
        r = np.argsort(np.argsort(v[ok]))
        pct[ok, c] = 100.0 * r / max(1, len(r) - 1)

    # 稳定性：把每人的棋局对半切，各自算特征，看最近邻是否还是同一人
    # 关键是标准化必须用队列的均值/方差，不能只用两行自己标准化
    rng = np.random.default_rng(7)
    halves = {}
    for p in P:
        ix = np.array(by[p])
        if len(ix) < 6:
            continue
        rng.shuffle(ix)
        halves[p] = (ix[:len(ix) // 2], ix[len(ix) // 2:])
    M2 = np.array([np.nanmean(X[halves[p][1]], 0)[cols] for p in P if p in halves])
    P2 = [p for p in P if p in halves]
    mu2 = np.nanmean(M2, 0)
    sd2 = np.nanstd(M2, 0)
    sd2[sd2 == 0] = 1.0
    Z2 = np.where(np.isnan((M2 - mu2) / sd2), 0.0, (M2 - mu2) / sd2)

    hit1 = hit3 = tot = 0
    for pi, p in enumerate(P2):
        a = np.nanmean(X[halves[p][0]], 0)[cols]
        za = (a - mu2) / sd2
        za = np.where(np.isnan(za), 0.0, za)
        d = np.sqrt((w * (Z2 - za) ** 2).sum(-1) / w.sum())
        top = np.argsort(d)[:3].tolist()
        tot += 1
        if pi in top[:1]:
            hit1 += 1
        if pi in top:
            hit3 += 1

    out = dict(
        meta=dict(cohort=len(P), features=USE, weights={f: round(float(sb[f]), 3) for f in USE},
                  mean={f: round(float(mu2[c]), 4) for c, f in enumerate(USE)},
                  sd={f: round(float(sd2[c]), 4) for c, f in enumerate(USE)},
                  min_games=MIN_GAMES, note="2010+、≥40 局、含贴目、60–400 手"),
        stability=dict(n=tot, top1=round(hit1 / max(1, tot), 4), top3=round(hit3 / max(1, tot), 4)),
        players={},
    )
    for pi, p in enumerate(P):
        nb = []
        for j in order[pi][:5]:
            nb.append(dict(player=P[j], dist=round(float(D[pi, j]), 3)))
        out["players"][p] = dict(
            n_games=int(len(by[p])),
            percentiles={f: round(float(pct[pi, c]), 1) for c, f in enumerate(USE)},
            values={f: (None if np.isnan(M[pi, cols[c]]) else round(float(M[pi, cols[c]]), 4))
                    for c, f in enumerate(USE)},
            neighbors=nb,
        )
    # 参考分布 + 队列外的棋手（≥10 局）也给出原始值，服务端可据此算分位
    dist = {f: [round(float(v), 6) for v in np.sort(M[~np.isnan(M[:, cols[c]]), cols[c]])]
            for c, f in enumerate(USE)}
    allv = {}
    for p, ix in by.items():
        if len(ix) < 10:
            continue
        v = np.nanmean(X[np.array(ix)], 0)[cols]
        if np.all(np.isnan(v)):
            continue
        allv[p] = dict(n_games=int(len(ix)),
                       values={f: (None if np.isnan(v[c]) else round(float(v[c]), 4))
                               for c, f in enumerate(USE)})
    out["reference"] = dist
    out["others"] = allv
    out["cohort"] = P

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"stability top1 {hit1/max(1,tot)*100:.1f}%  top3 {hit3/max(1,tot)*100:.1f}%  n={tot}")
    print("->", OUT)


if __name__ == "__main__":
    main()
