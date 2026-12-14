#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10c：辨识特征的变体网格——几元组、看开局还是看全局、要不要精确前缀指纹。

全部用多项朴素贝叶斯（同一套 5 折、同一批行），只比较表征。
"""
import itertools
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")

F = 1 << 17
ALPHA = 0.05
MS = [20, 40, 80, 150]


def tok_ids(coords, plies, m, n_true, grams, plycap, prefix):
    n = min(m, n_true)
    if n < 2:
        return np.zeros(0, dtype=np.int64)
    c = coords[:n].astype(np.int64)
    p = plies[:n].astype(np.int64)
    keep = p <= plycap
    c, p = c[keep], p[keep]
    out = []
    if "uni" in grams:
        out.append(c * 4 + np.minimum(p // 40, 3) + 1)
    if "bi" in grams and len(c) > 1:
        out.append(((c[:-1] * 361 + c[1:]) % 65536) + 300000)
    if "tri" in grams and len(c) > 2:
        out.append(((c[:-2] * 131 + c[1:-1] * 19 + c[2:]) % 131072) + 400000)
    if prefix:
        for L in (6, 10, 14):
            if len(c) >= L:
                h = 0
                for v in c[:L]:
                    h = (h * 361 + int(v)) % 100003
                out.append(np.array([h + 600000 + L * 100003], dtype=np.int64))
    return (np.concatenate(out) % F) if out else np.zeros(0, dtype=np.int64)


def run(name, coords, plies, y, fold, lens, P, grams, plycap, prefix):
    t0 = time.time()
    N = len(y)
    rows_l, tok_l = [], []
    for i in range(N):
        t = tok_ids(coords[i], plies[i], 60, lens[i], grams, plycap, prefix)
        if len(t):
            rows_l.append(np.full(len(t), i, dtype=np.int32))
            tok_l.append(t)
    rows = np.concatenate(rows_l); toks = np.concatenate(tok_l)
    indptr = np.zeros(N + 1, dtype=np.int64)
    np.add.at(indptr, rows + 1, 1)
    indptr = np.cumsum(indptr)
    pred = np.full(N, -1, dtype=np.int32)
    top5 = np.zeros((N, 5), dtype=np.int32)
    for f in range(5):
        tr, te = fold != f, fold == f
        keep = tr[rows]
        C = np.bincount(y[rows[keep]].astype(np.int64) * F + toks[keep],
                        minlength=P * F).reshape(P, F) + ALPHA
        L = np.log(C / C.sum(1, keepdims=True)).astype(np.float32)
        qi = np.flatnonzero(te)
        S = np.zeros((len(qi), P), dtype=np.float32)
        for j, i in enumerate(qi):
            a, b = indptr[i], indptr[i + 1]
            if a != b:
                S[j] = L[:, toks[a:b]].sum(1)
        o = np.argsort(-S, axis=1)
        pred[qi] = o[:, 0]; top5[qi] = o[:, :5]
    ok = pred == y; t5 = (top5 == y[:, None]).any(1)
    r = dict(cfg=name, top1=round(float(ok.mean()), 4), top5=round(float(t5.mean()), 4),
             sec=round(time.time() - t0, 1))
    print(f"{name:<34} top1 {100*r['top1']:5.1f}%  top5 {100*r['top5']:5.1f}%  {r['sec']}s", flush=True)
    return r


def main():
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    coords, plies, y, fold = d["coords"], d["plies"], d["y"].astype(np.int64), d["fold"]
    lens = (plies > 0).sum(1)
    P = len(meta["players"])
    print("rows", len(y), "P", P, flush=True)
    cfg = [
        ("uni+bi  ply<=60",   ("uni", "bi"), 60, False),
        ("uni+bi  ply<=150",  ("uni", "bi"), 150, False),
        ("uni+bi+tri ply<=60", ("uni", "bi", "tri"), 60, False),
        ("uni+bi+tri ply<=150", ("uni", "bi", "tri"), 150, False),
        ("uni+bi+tri+pfx ply<=60", ("uni", "bi", "tri"), 60, True),
        ("bi+tri  ply<=60",   ("bi", "tri"), 60, False),
        ("uni     ply<=60",   ("uni",), 60, False),
    ]
    res = [run(n, coords, plies, y, fold, lens, P, g, pc, pf) for n, g, pc, pf in cfg]
    json.dump(res, open(os.path.join(WORK, "e10c_variants.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
