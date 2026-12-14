#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10b：把「质心余弦」换成「多项朴素贝叶斯」，看辨识上限能推到哪。

同一份 token 流（本人着法的一元×阶段 + 二元 + 前 20 手精确位置），
每类累计 tf 计数，加 α 平滑，查询取 Σ log P(token|class)。
"""
import json
import os
import time

import numpy as np

import p33_id_eval as base

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
MS = [10, 20, 40, 80, 150]
ALPHA = 0.05


def main():
    t0 = time.time()
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    coords, plies = d["coords"], d["plies"]
    y, fold = d["y"].astype(np.int64), d["fold"]
    P = len(meta["players"])
    N = len(y)
    lens = (plies > 0).sum(1)
    print(f"rows {N} players {P}", flush=True)

    out = {}
    for m in MS:
        rows, toks = base.build_all(coords, plies, m, lens)
        indptr = np.zeros(N + 1, dtype=np.int64)
        np.add.at(indptr, rows + 1, 1)
        indptr = np.cumsum(indptr)
        starts, sizes = base.group_stats(rows, toks)
        counts = np.repeat(sizes, sizes).astype(np.float64)
        print(f"m={m}: {len(toks)} tokens ({time.time()-t0:.0f}s)", flush=True)

        pred = np.full(N, -1, dtype=np.int32)
        top5 = np.zeros((N, 5), dtype=np.int32)
        for f in range(5):
            tr = fold != f
            te = ~tr
            keep = tr[rows]
            lin = y[rows[keep]].astype(np.int64) * base.F + toks[keep]
            C = np.bincount(lin, weights=counts[keep], minlength=P * base.F).reshape(P, base.F)
            L = np.log((C + ALPHA) / (C.sum(1, keepdims=True) + ALPHA * base.F)).astype(np.float32)
            qi = np.flatnonzero(te)
            S = np.zeros((len(qi), P), dtype=np.float32)
            for j, i in enumerate(qi):
                a, b = indptr[i], indptr[i + 1]
                if a == b:
                    continue
                S[j] = L[:, toks[a:b]].sum(1)
            o = np.argsort(-S, axis=1)
            pred[qi] = o[:, 0]
            top5[qi] = o[:, :5]
            print(f"  fold {f} ({time.time()-t0:.0f}s)", flush=True)
        ok = pred == y
        t5 = (top5 == y[:, None]).any(1)
        out[str(m)] = dict(top1=round(float(ok.mean()), 4), top5=round(float(t5.mean()), 4))
        print(f"m={m} NB top1 {100*ok.mean():.1f}%  top5 {100*t5.mean():.1f}%", flush=True)

    json.dump(dict(alpha=ALPHA, results=out, meta=dict(P=P, N=N, seconds=round(time.time()-t0, 1))),
              open(os.path.join(WORK, "e10b_nb.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("done", time.time() - t0, flush=True)


if __name__ == "__main__":
    main()
