#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10d：判别式多项 logistic（numpy 手写 SGD），比朴素贝叶斯的独立假设更强。

W:(P,F) 稀疏行更新；每篇文档按 token 出现次数累加梯度；
L2 衰减 + 学习率指数衰减；5 折同一协议。
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")

F = 1 << 17
EPOCHS = 12


def tok_ids(coords, plies, m, n_true, plycap=150):
    n = min(m, n_true)
    if n < 2:
        return np.zeros(0, dtype=np.int64)
    c = coords[:n].astype(np.int64)
    p = plies[:n].astype(np.int64)
    keep = p <= plycap
    c, p = c[keep], p[keep]
    out = [c * 4 + np.minimum(p // 40, 3) + 1]
    if len(c) > 1:
        out.append(((c[:-1] * 361 + c[1:]) % 65536) + 300000)
    if len(c) > 2:
        out.append(((c[:-2] * 131 + c[1:-1] * 19 + c[2:]) % 131072) + 400000)
    return np.concatenate(out) % F


def build_index(coords, plies, m, lens):
    N = len(lens)
    rows_l, tok_l = [], []
    for i in range(N):
        t = tok_ids(coords[i], plies[i], m, lens[i])
        if len(t):
            rows_l.append(np.full(len(t), i, dtype=np.int32))
            tok_l.append(t)
    rows = np.concatenate(rows_l); toks = np.concatenate(tok_l)
    indptr = np.zeros(N + 1, dtype=np.int64)
    np.add.at(indptr, rows + 1, 1)
    return np.cumsum(indptr), toks


def evaluate(W, b, indptr, toks, idx, y):
    pred = np.empty(len(idx), dtype=np.int32)
    top5 = np.empty((len(idx), 5), dtype=np.int32)
    for j, i in enumerate(idx):
        a, c = indptr[i], indptr[i + 1]
        if a == c:
            pred[j] = 0; top5[j] = 0; continue
        u, inv = np.unique(toks[a:c], return_inverse=True)
        cnt = np.bincount(inv).astype(np.float32)
        z = (W[u] * cnt[:, None]).sum(0) + b
        o = np.argsort(-z)[:5]
        pred[j] = o[0]; top5[j] = o
    ok = pred == y[idx]
    t5 = (top5 == y[idx][:, None]).any(1)
    return float(ok.mean()), float(t5.mean())


def run(m, y, fold, indptr, toks, P, lr0=0.2, wd=2e-5, epochs=EPOCHS, seed=0):
    t0 = time.time()
    N = len(y)
    rng = np.random.default_rng(seed)
    pred = np.full(N, -1, dtype=np.int32)
    top5 = np.zeros((N, 5), dtype=np.int32)
    for f in range(5):
        W = np.zeros((P, F), dtype=np.float32)
        b = np.zeros(P, dtype=np.float32)
        tr = np.flatnonzero(fold != f)
        te = np.flatnonzero(fold == f)
        lr = lr0
        for ep in range(epochs):
            order = rng.permutation(tr)
            for i in order:
                a, c = indptr[i], indptr[i + 1]
                if a == c:
                    continue
                u, inv = np.unique(toks[a:c], return_inverse=True)
                cnt = np.bincount(inv).astype(np.float32)
                z = (W[u] * cnt[:, None]).sum(0) + b
                z -= z.max()
                p = np.exp(z); p /= p.sum()
                g = p; g[y[i]] -= 1.0
                g /= cnt.sum()
                W[u] -= lr * (g[None, :] * cnt[:, None])
                b -= lr * g
            W *= (1.0 - wd)
            lr *= 0.82
            acc, t5 = evaluate(W, b, indptr, toks, te, y)
            print(f"  fold{f} ep{ep+1}: val top1 {100*acc:.2f}% top5 {100*t5:.2f}% ({time.time()-t0:.0f}s)", flush=True)
        # 末轮写回
        for j, i in enumerate(te):
            a, c = indptr[i], indptr[i + 1]
            u, inv = np.unique(toks[a:c], return_inverse=True)
            cnt = np.bincount(inv).astype(np.float32)
            z = (W[u] * cnt[:, None]).sum(0) + b
            o = np.argsort(-z)[:5]
            pred[i] = o[0]; top5[i] = o
    ok = pred == y; t5 = (top5 == y[:, None]).any(1)
    r = dict(m=m, top1=round(float(ok.mean()), 4), top5=round(float(t5.mean()), 4),
             sec=round(time.time() - t0, 1))
    print(f"m={m} LR top1 {100*r['top1']:.1f}% top5 {100*r['top5']:.1f}% {r['sec']}s", flush=True)
    return r


def main():
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    coords, plies = d["coords"], d["plies"]
    y, fold = d["y"].astype(np.int64), d["fold"]
    lens = (plies > 0).sum(1)
    P = len(meta["players"])
    res = []
    for m in (20, 60):
        indptr, toks = build_index(coords, plies, m, lens)
        print(f"m={m} tokens {len(toks)}", flush=True)
        res.append(run(m, y, fold, indptr, toks, P))
    json.dump(res, open(os.path.join(WORK, "e10d_lr.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
