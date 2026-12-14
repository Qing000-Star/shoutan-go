#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10f：同一棋手多局证据聚合 + NB/质心 秩融合，量出「攒几盘才认得出」。"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
F = 1 << 17
ALPHA = 0.05
M = 20


def tok_ids(coords, plies, m, n_true, pfx=True):
    n = min(m, n_true)
    if n < 2:
        return np.zeros(0, np.int64)
    c = coords[:n].astype(np.int64)
    p = plies[:n].astype(np.int64)
    out = [c * 4 + np.minimum(p // 40, 3) + 1]
    if len(c) > 1:
        out.append(((c[:-1] * 361 + c[1:]) % 65536) + 300000)
    if pfx:
        for L in (6, 10, 14):
            if len(c) >= L:
                h = 0
                for v in c[:L]:
                    h = (h * 361 + int(v)) % 100003
                out.append(np.array([h + 600000 + L * 100003], np.int64))
    return np.concatenate(out) % F


def main():
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    P = len(meta["players"])
    coords, plies, X = d["coords"], d["plies"], d["X"]
    y, fold = d["y"].astype(np.int64), d["fold"]
    N = len(y)
    lens = (plies > 0).sum(1)
    rows_l, tok_l = [], []
    for i in range(N):
        t = tok_ids(coords[i], plies[i], M, lens[i])
        if len(t):
            rows_l.append(np.full(len(t), i, np.int32)); tok_l.append(t)
    rows = np.concatenate(rows_l); toks = np.concatenate(tok_l)
    indptr = np.zeros(N + 1, np.int64); np.add.at(indptr, rows + 1, 1); indptr = np.cumsum(indptr)

    Xn = np.nan_to_num(X, nan=0.0)
    Xz = (Xn - Xn.mean(0)) / (Xn.std(0) + 1e-9)

    # 全量堆分数
    S_nb = np.zeros((N, P), np.float32)
    S_cos = np.zeros((N, P), np.float32)
    for f in range(5):
        tr, te = fold != f, fold == f
        keep = tr[rows]
        C = np.bincount(y[rows[keep]] * F + toks[keep], minlength=P * F).reshape(P, F) + ALPHA
        L = np.log(C / C.sum(1, keepdims=True)).astype(np.float32)
        del C
        cnt = np.bincount(y[tr], minlength=P).astype(np.float32)
        cent = np.zeros((P, Xz.shape[1]), np.float32)
        np.add.at(cent, y[tr], Xz[tr])
        cent /= cnt[:, None] + 1e-9
        nrm = np.linalg.norm(cent, axis=1) + 1e-9
        for i in np.flatnonzero(te):
            a, b = indptr[i], indptr[i + 1]
            if a != b:
                S_nb[i] = L[:, toks[a:b]].sum(1)
            v = Xz[i] / (np.linalg.norm(Xz[i]) + 1e-9)
            S_cos[i] = cent @ v / nrm
        del L
        print(f"fold{f} ({f+1}/5)", flush=True)

    out = {}
    # 1) 单局
    out["single_nb"] = round(float((S_nb.argmax(1) == y).mean()), 4)
    # 2) 秩融合
    r1 = np.argsort(np.argsort(-S_nb, 1), 1)
    r2 = np.argsort(np.argsort(-S_cos, 1), 1)
    fused = -(0.7 * r1 + 0.3 * r2)
    out["fusion"] = round(float((fused.argmax(1) == y).mean()), 4)
    # 3) 同人多局聚合
    rng = np.random.default_rng(0)
    for k in (2, 3, 5, 10, 20):
        idx_by_p = {}
        for i in range(N):
            idx_by_p.setdefault(y[i], []).append(i)
        hits = tot = 0
        for p, idx in idx_by_p.items():
            if len(idx) < k:
                continue
            for _ in range(4):
                sel = rng.choice(idx, size=k, replace=False)
                s = S_nb[sel].mean(0)
                hits += int(s.argmax() == p); tot += 1
        out[f"agg_{k}"] = round(hits / max(tot, 1), 4)
        out[f"agg_{k}_n"] = tot
        print(f"agg k={k}: {100*out[f'agg_{k}']:.1f}% (n={tot})", flush=True)
    json.dump(out, open(os.path.join(WORK, "e10f_agg.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(out)


if __name__ == "__main__":
    main()
