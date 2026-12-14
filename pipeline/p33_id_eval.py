#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10：棋风辨识的最强形态——给定一局里某方的前 m 手，他/她是 376 人里的谁？

三种表征，5 折按局切分（同一局的对手方永远不在训练里）：
  hand   ：13 项手工特征，z 分后与「个人质心」比余弦
  ngram  ：本人着法的一元（落点×阶段）+ 二元（相邻两手组合）+ 前 20 手精确位置，TF-IDF 质心
  both   ：两种余弦各占一半
"""
import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")

MS = [10, 20, 40, 80, 150]
B_BIGRAM = 32768
BASE_B = 1083 + B_BIGRAM
F = BASE_B + 20 * 361


def tokens(coords, plies, m, n_true=None):
    n = min(m, len(coords) if n_true is None else n_true)
    if n < 1:
        return np.zeros(0, dtype=np.int32)
    c = coords[:n].astype(np.int32)
    p = plies[:n].astype(np.int32)
    phase = np.where(p <= 50, 0, np.where(p <= 150, 1, 2))
    uni = c + 361 * phase
    big = np.zeros(max(0, n - 1), dtype=np.int32)
    if n > 1:
        big = (c[:-1] * 361 + c[1:]) % B_BIGRAM + 1083
    o = np.where(p <= 20, BASE_B + (p - 1) * 361 + c, -1)
    return np.concatenate([uni, big, o[o >= 0]]).astype(np.int32)


def build_all(coords, plies, m, lens):
    rows, toks = [], []
    for i in range(len(coords)):
        t = tokens(coords[i], plies[i], m, lens[i])
        rows.append(np.full(len(t), i, dtype=np.int32))
        toks.append(t)
    rows = np.concatenate(rows)
    toks = np.concatenate(toks)
    order = np.lexsort((toks, rows))
    return rows[order], toks[order]


def group_stats(rows, toks):
    """已按 (row,tok) 排序 → 每组的起点与组内计数。"""
    n = len(rows)
    new = np.ones(n, dtype=bool)
    new[1:] = (rows[1:] != rows[:-1]) | (toks[1:] != toks[:-1])
    starts = np.flatnonzero(new)
    sizes = np.diff(np.append(starts, n))
    return starts, sizes


def centroid_matrix(rows, toks, y, P, mask_rows, starts, sizes):
    """只用 mask 文档：idf、tf、质心。→ (P,F) float32，行已 L2。"""
    doc_mask = mask_rows[rows[starts]]
    df = np.bincount(toks[starts][doc_mask], minlength=F).astype(np.float64)
    D = float(doc_mask.sum())
    idf = np.log((1 + D) / (1 + df)) + 1.0
    counts = np.repeat(sizes, sizes).astype(np.float64)
    w = (1.0 + np.log(counts)) * idf[toks]
    keep = mask_rows[rows]
    lin = y[rows[keep]].astype(np.int64) * F + toks[keep]
    C = np.bincount(lin, weights=w[keep], minlength=P * F).reshape(P, F).astype(np.float32)
    nrm = np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
    return C / nrm, idf


def query_weights(indptr, toks, starts, sizes, idf, N):
    """查询文档的 tf-idf 权重（与训练同 idf），并按行 L2 归一。"""
    counts = np.repeat(sizes, sizes).astype(np.float64)
    w = (1.0 + np.log(counts)) * idf[toks]
    rows = np.repeat(np.arange(N), np.diff(indptr))
    nrm = np.sqrt(np.bincount(rows, weights=w * w, minlength=N)) + 1e-9
    return w / nrm[rows]


def score_rows(C, indptr, toks, qw, idx_rows, P):
    out = np.zeros((len(idx_rows), P), dtype=np.float32)
    for j, i in enumerate(idx_rows):
        a, b = indptr[i], indptr[i + 1]
        if a == b:
            continue
        out[j] = (C[:, toks[a:b]].T * qw[a:b, None]).sum(0)
    return out


def main():
    t0 = time.time()
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    coords, plies = d["coords"], d["plies"]
    X, y, fold = d["X"], d["y"].astype(np.int64), d["fold"]
    names = meta["players"]
    P = len(names)
    N = len(y)
    print(f"rows {N}  players {P}  chance {100/P:.3f}%", flush=True)

    res = {m: {} for m in MS}
    per_player = {}
    conf_all = np.zeros((P, P), dtype=np.int32)

    for m in MS:
        lens = (plies > 0).sum(1)
        rows, toks = build_all(coords, plies, m, lens)
        indptr = np.zeros(N + 1, dtype=np.int64)
        np.add.at(indptr, rows + 1, 1)
        indptr = np.cumsum(indptr)
        starts, sizes = group_stats(rows, toks)
        print(f"m={m}: {len(toks)} tokens  ({time.time()-t0:.0f}s)", flush=True)

        preds = {k: np.full(N, -1, dtype=np.int32) for k in ("hand", "ngram", "both")}
        top5s = {k: np.zeros((N, 5), dtype=np.int32) for k in ("hand", "ngram", "both")}

        for f in range(5):
            tr = fold != f
            te = ~tr
            # hand
            mu = X[tr].mean(0)
            sd = X[tr].std(0) + 1e-9
            Z = np.nan_to_num((X - mu) / sd)
            H = np.zeros((P, X.shape[1]), dtype=np.float64)
            np.add.at(H, y[tr], Z[tr])
            H /= np.linalg.norm(H, axis=1, keepdims=True) + 1e-9
            Qh = Z / (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9)
            Sh = Qh @ H.T
            # ngram
            C, idf = centroid_matrix(rows, toks, y, P, tr, starts, sizes)
            qw = query_weights(indptr, toks, starts, sizes, idf, N)
            qi = np.flatnonzero(te)
            Sn = score_rows(C, indptr, toks, qw, qi, P)

            for key, S in (("hand", Sh[qi]), ("ngram", Sn)):
                o = np.argsort(-S, axis=1)
                preds[key][qi] = o[:, 0]
                top5s[key][qi] = o[:, :5]
            Sb = 0.5 * Sh[qi] + 0.5 * Sn
            o = np.argsort(-Sb, axis=1)
            preds["both"][qi] = o[:, 0]
            top5s["both"][qi] = o[:, :5]
            print(f"  fold {f}  ({time.time()-t0:.0f}s)", flush=True)

        for k in preds:
            ok = preds[k] == y
            t5 = (top5s[k] == y[:, None]).any(1)
            res[m][k] = (float(ok.mean()), float(t5.mean()))
            if m == MS[-1] and k == "both":
                np.add.at(conf_all, (y[ok == False], preds[k][ok == False]), 1)  # noqa: E712
                pp = {}
                for i in range(N):
                    pp.setdefault(int(y[i]), []).append(1.0 if ok[i] else 0.0)
                per_player = {names[k2]: round(float(np.mean(v)), 4) for k2, v in pp.items()}
        print("  " + "  ".join(f"{k}:{100*res[m][k][0]:.1f}%/{100*res[m][k][1]:.1f}%" for k in preds), flush=True)

    best = {k: max(MS, key=lambda m: res[m][k][0]) for k in ("hand", "ngram", "both")}
    out = dict(meta=dict(players=P, rows=N, chance=round(100.0 / P, 3), m=MS,
                         seconds=round(time.time() - t0, 1)),
               results={str(m): {k: dict(top1=round(v[0], 4), top5=round(v[1], 4))
                                 for k, v in res[m].items()} for m in MS},
               best={k: [best[k], dict(top1=round(res[best[k]][k][0], 4),
                                       top5=round(res[best[k]][k][1], 4))] for k in best},
               per_player=per_player,
               names=names)
    json.dump(out, open(os.path.join(WORK, "e10_identity.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    top_conf = np.dstack(np.unravel_index(np.argsort(-conf_all.ravel())[:12], conf_all.shape))[0]
    json.dump([dict(true=names[a], pred=names[b], n=int(conf_all[a, b])) for a, b in top_conf],
              open(os.path.join(WORK, "e10_confusions.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("best:", {k: (best[k], round(res[best[k]][k][0], 4)) for k in best}, flush=True)
    print(f"done {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
