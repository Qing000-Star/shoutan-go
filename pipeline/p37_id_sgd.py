#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10d：判别式多项 logistic（批量 SGD，numpy）。用批次内的 reduceat 做分段求和。"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
F = 1 << 17
EPOCHS = int(os.environ.get("EP", "8"))
LR0 = float(os.environ.get("LR", "1.0"))
BATCH = 32


def tok_ids(coords, plies, m, n_true, plycap=60):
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


def build(coords, plies, m, lens):
    N = len(lens)
    rows_l, tok_l = [], []
    for i in range(N):
        t = tok_ids(coords[i], plies[i], m, lens[i])
        if len(t):
            rows_l.append(np.full(len(t), i, dtype=np.int32)); tok_l.append(t)
    rows = np.concatenate(rows_l); toks = np.concatenate(tok_l)
    indptr = np.zeros(N + 1, dtype=np.int64)
    np.add.at(indptr, rows + 1, 1)
    return np.cumsum(indptr), toks


def predict(W, b, indptr, toks, idx):
    P = W.shape[0]
    pred = np.zeros(len(idx), dtype=np.int32)
    top5 = np.zeros((len(idx), 5), dtype=np.int32)
    for j, i in enumerate(idx):
        a, c = indptr[i], indptr[i + 1]
        if a == c:
            top5[j] = np.arange(5); continue
        z = W[:, toks[a:c]].sum(1) + b
        o = np.argsort(-z)[:5]
        pred[j] = o[0]; top5[j] = o
    return pred, top5


def train_eval(m, y, fold, indptr, toks, P, mode):
    N = len(y); t0 = time.time()
    rng = np.random.default_rng(0)
    pred = np.full(N, -1, np.int32); top5 = np.zeros((N, 5), np.int32)
    for f in range(5):
        W = np.zeros((P, F), np.float32); b = np.zeros(P, np.float32)
        tr = np.flatnonzero(fold != f); te = np.flatnonzero(fold == f)
        lr = LR0
        for ep in range(EPOCHS):
            order = tr[rng.permutation(len(tr))]
            for s in range(0, len(order), BATCH):
                docs = order[s:s + BATCH]
                docs = docs[indptr[docs + 1] > indptr[docs]]
                if not len(docs):
                    continue
                Z = np.empty((len(docs), P), np.float32)
                segs = []
                for k, d in enumerate(docs):
                    a, c = indptr[d], indptr[d + 1]
                    tk = toks[a:c]
                    segs.append(tk)
                    Z[k] = W[:, tk].sum(1) + b
                Z -= Z.max(1, keepdims=True)
                E = np.exp(Z); E /= E.sum(1, keepdims=True)
                g = E; g[np.arange(len(docs)), y[docs]] -= 1.0
                g /= np.array([len(t) for t in segs], np.float32)[:, None]
                for k, d in enumerate(docs):
                    np.add.at(W.T, segs[k], (-lr * g[k]))
                b -= lr * g.sum(0)
            W *= (1 - 3e-6)
            lr *= 0.88
            if ep == EPOCHS - 1:
                p_, t_ = predict(W, b, indptr, toks, te)
                pred[te] = p_; top5[te] = t_
            acc = 0.0
            print(f"  fold{f} ep{ep+1} wd lr={lr:.3f} ({time.time()-t0:.0f}s)", flush=True)
        p_, t_ = predict(W, b, indptr, toks, te)
        pred[te] = p_; top5[te] = t_
        print(f"  fold{f} done top1 {100*(p_==y[te]).mean():.2f}% ({time.time()-t0:.0f}s)", flush=True)
    ok = pred == y; t5 = (top5 == y[:, None]).any(1)
    r = dict(m=m, epochs=EPOCHS, top1=round(float(ok.mean()), 4), top5=round(float(t5.mean()), 4),
             sec=round(time.time() - t0, 1))
    print(f"m={m} SGD top1 {100*r['top1']:.1f}% top5 {100*r['top5']:.1f}% {r['sec']}s", flush=True)
    return r


def main():
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    coords, plies = d["coords"], d["plies"]
    y, fold = d["y"].astype(np.int64), d["fold"]
    lens = (plies > 0).sum(1)
    P = len(meta["players"])
    ms = [int(x) for x in sys.argv[1:]] or [20]
    res = []
    for m in ms:
        indptr, toks = build(coords, plies, m, lens)
        print(f"m={m} tokens {len(toks)}", flush=True)
        res.append(train_eval(m, y, fold, indptr, toks, P, "sgd"))
    json.dump(res, open(os.path.join(WORK, "e10d_sgd.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
