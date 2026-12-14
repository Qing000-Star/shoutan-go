#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E2 升级：棋风的"分半可辨识度"

旧版只算了特征的分半相关系数（4 个特征、368 位棋手）。
新版换一个更能说服人的问法：

  把每位棋手的棋局随机切成两半，各算一组棋风特征。
  拿一半去全库里找"最像的那一半"——能不能找回同一个人？

不需要假设特征线性可加，也直接给出可比尺度（随机猜 = 1/N）。
同时给出每个特征的分半相关与 Spearman-Brown 校正值。
"""
import json
import os
import time

import numpy as np

import sgfutil

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "e2_identifiability.json")

MIN_GAMES = 40
N_SPLITS = 60
SEED = 20261212

# 去掉 "n"（局数）：它反映数据供给，不是棋风，留着会虚高
FEATS = ["line3", "line4", "line5", "contact", "tenuki", "near", "corner",
         "corner_ent", "open_line3", "open_line4", "mid_line3", "mid_line4",
         "star_first"]
EXCL = {"n"}
F = len(FEATS)
NAN = np.nan


def feats(seq):
    a = np.array(seq, dtype=np.int16)
    n = len(a)
    x, y = a[:, 0], a[:, 1]
    ok = (x >= 0) & (y >= 0)
    if ok.sum() < 20:
        return None
    small = np.minimum(np.minimum(x, 18 - x), np.minimum(y, 18 - y))
    line = np.where(ok, small + 1, 0)
    # 手数相位
    idx = np.arange(n)
    ph0, ph1 = idx < 50, (idx >= 50) & (idx < 150)
    # 与上一手切比雪夫距离
    d = np.full(n, np.nan)
    d[1:] = np.abs(a[1:, :2] - a[:-1, :2]).max(1)
    d[~ok] = np.nan
    contact = np.nanmean((d <= 1).astype(float)) if np.any(~np.isnan(d)) else NAN
    d60 = d[:60]
    tenuki = np.nanmean((d60 >= 5).astype(float)) if np.any(~np.isnan(d60)) else NAN
    # 与前 30 手的最近距离（向量化滑窗）
    near = np.full(n, np.inf)
    for k in range(1, 31):
        if k >= n:
            break
        pv = np.full((n, 2), -1)
        pv[k:] = a[:-k, :2]
        dd = np.abs(a[:, :2] - pv).max(1)
        near = np.where(pv[:, 0] >= 0, np.minimum(near, dd), near)
    near[~ok] = np.inf
    near_v = float(np.mean(near[np.isfinite(near)])) if np.any(np.isfinite(near)) else NAN
    # 角部
    in_corner = ok & (((x < 7) | (x > 11)) & ((y < 7) | (y > 11)))
    corner = float(in_corner.mean())
    q = np.where(in_corner, (x > 9).astype(int) * 2 + (y > 9).astype(int), -1)[:20]
    q = q[q >= 0]
    if len(q):
        p4 = np.bincount(q, minlength=4) / len(q)
        cent = -float(np.sum(p4 * np.log(p4 + 1e-12)))
    else:
        cent = NAN
    def lr(ph, ln):
        m = ok & (line == ln) & ph
        t = ok & ph
        return float(m.sum() / t.sum()) if t.sum() else NAN
    star = 0.0
    fi = int(np.argmax(ok))
    if ok[fi]:
        if (x[fi], y[fi]) in ((3, 15), (15, 15), (3, 3), (15, 3)):
            star = 1.0
    return [float((ok & (line == 3)).sum() / ok.sum()),
            float((ok & (line == 4)).sum() / ok.sum()),
            float((ok & (line == 5)).sum() / ok.sum()),
            contact, tenuki, near_v, corner, cent,
            lr(ph0, 3), lr(ph0, 4), lr(ph1, 3), lr(ph1, 4),
            star, n / 400.0]


def main():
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
    print(f"games {len(games)} ({time.time()-t0:.0f}s)", flush=True)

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
        f = feats(seq)
        if f is None:
            continue
        rows.append(f[:-1])
        gids.append(g["id"])
    X = np.array(rows, dtype=np.float64)
    print(f"feature matrix {X.shape} ({time.time()-t0:.0f}s)", flush=True)

    pos = {gid: i for i, gid in enumerate(gids)}
    by = {}
    for g in games:
        i = pos.get(g["id"])
        if i is None:
            continue
        for p in (g["black"], g["white"]):
            by.setdefault(p, []).append(i)
    players = sorted(p for p, ix in by.items() if len(ix) >= MIN_GAMES)
    by = {p: np.array(by[p]) for p in players}
    P = len(players)
    print(f"players ≥{MIN_GAMES}: {P} ({time.time()-t0:.0f}s)", flush=True)

    rng = np.random.default_rng(SEED)
    hits, top5 = [], []
    corr_sum = np.zeros(F)
    same_all, diff_all = [], []

    def agg(ix):
        return np.nanmean(X[ix], axis=0)

    for s in range(N_SPLITS):
        X1 = np.zeros((P, F))
        X2 = np.zeros((P, F))
        for i, p in enumerate(players):
            ix = by[p]
            perm = rng.permutation(len(ix))
            h = len(ix) // 2
            X1[i] = agg(ix[perm[:h]])
            X2[i] = agg(ix[perm[h:]])
        Z = np.vstack([X1, X2])
        mu, sd = np.nanmean(Z, 0), np.nanstd(Z, 0) + 1e-9
        A = np.nan_to_num((X1 - mu) / sd)
        B = np.nan_to_num((X2 - mu) / sd)
        for k in range(F):
            m = ~(np.isnan(X1[:, k]) | np.isnan(X2[:, k]))
            if m.sum() > 30:
                c = np.corrcoef(X1[m, k], X2[m, k])[0, 1]
                if np.isfinite(c):
                    corr_sum[k] += c
        A = A / (np.linalg.norm(A, axis=1, keepdims=True) + 1e-9)
        B = B / (np.linalg.norm(B, axis=1, keepdims=True) + 1e-9)
        S = A @ B.T
        hits.append(float((S.argmax(1) == np.arange(P)).mean()))
        top5.append(float((np.argsort(-S, axis=1)[:, :5] == np.arange(P)[:, None]).any(1).mean()))
        if s == 0:
            same_all = np.diag(S)
            diff_all = S[~np.eye(P, dtype=bool)]
        if (s + 1) % 10 == 0:
            print(f"  split {s+1}/{N_SPLITS} acc {np.mean(hits)*100:.1f}% "
                  f"({time.time()-t0:.0f}s)", flush=True)

    corr = corr_sum / N_SPLITS
    acc = float(np.mean(hits))
    auc = float((same_all[:, None] > diff_all[None, :]).mean())
    out = dict(
        meta=dict(players=P, min_games=MIN_GAMES, splits=N_SPLITS, feats=FEATS,
                  seconds=round(time.time() - t0, 1)),
        identification=dict(accuracy=round(acc, 4), chance=round(1.0 / P, 5),
                           lift=round(acc * P, 2), auc=round(auc, 4),
                           sd=round(float(np.std(hits)), 4),
                           top5=round(float(np.mean(top5)), 4)),
        reliability={f: round(float(c), 3) for f, c in zip(FEATS, corr)},
        spearman_brown={f: round(float(2 * c / (1 + c)), 3) for f, c in zip(FEATS, corr)},
    )
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"\n辨识准确率 {acc*100:.2f}%  随机 {100/P:.2f}%  提升 {acc*P:.1f}×  AUC {auc:.3f}")
    print("特征分半相关（SB 校正）：")
    for f, c in sorted(zip(FEATS, corr), key=lambda t: -t[1]):
        print(f"  {f:12s} r={c:+.3f}  SB={2*c/(1+c):+.3f}")
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
