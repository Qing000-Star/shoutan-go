#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10e：在 NB 打分矩阵上加「可用的先验」，看辨识能推到多高。

变体：
  base      只用棋风（一元×阶段 + 二元 + 开局精确位置，m=20）
  year      候选集限制在「该年仍在活跃」的棋手（活跃区间只用训练折算）
  opp       加 log P(对手 | 棋手)（共现次数，只用训练折）
  year+opp  两者叠加
  year+opp+school  再加同棋院先验
"""
import json
import os
import sys
import time
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

F = 1 << 17
ALPHA = 0.05
M = 20
LAMBDA_OPP = 1.0


def tok_ids(coords, plies, m, n_true):
    n = min(m, n_true)
    if n < 2:
        return np.zeros(0, dtype=np.int64)
    c = coords[:n].astype(np.int64)
    p = plies[:n].astype(np.int64)
    out = [c * 4 + np.minimum(p // 40, 3) + 1]
    if len(c) > 1:
        out.append(((c[:-1] * 361 + c[1:]) % 65536) + 300000)
    for L in (6, 10, 14):
        if len(c) >= L:
            h = 0
            for v in c[:L]:
                h = (h * 361 + int(v)) % 100003
            out.append(np.array([h + 600000 + L * 100003], dtype=np.int64))
    return np.concatenate(out) % F


def replay_rows():
    """按 p32 的同一顺序重建每行元数据：name / opp / year。"""
    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if (g.get("year") or 0) < 2010:
            continue
        if not (60 <= (g.get("moves") or 0) <= 400):
            continue
        games.append(g)
    cnt = defaultdict(int)
    for g in games:
        for p in (g["black"], g["white"]):
            cnt[p] += 1
    queued = {p for p, c in cnt.items() if c >= 40}
    mv = {json.loads(l)["id"]: json.loads(l)["mv"]
          for l in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8")}
    names, opps, years = [], [], []
    for g in games:
        raw = mv.get(g["id"])
        if not raw:
            continue
        seq = {0: 0, 1: 0}
        for ply, (col, pq) in enumerate(sgfutil.split_mv(raw), 1):
            if len(pq) == 2 and 0 <= ord(pq[0]) - 97 < 19 and 0 <= ord(pq[1]) - 97 < 19:
                seq[0 if col == "B" else 1] += 1
        for side, name in ((0, g["black"]), (1, g["white"])):
            if name not in queued:
                continue
            if min(seq[side], 150) < 10:
                continue
            names.append(name)
            opps.append(g["white"] if side == 0 else g["black"])
            years.append(g["year"])
    return names, opps, years


def main():
    t0 = time.time()
    d = np.load(os.path.join(WORK, "id_ds.npz"))
    meta = json.load(open(os.path.join(WORK, "id_ds.meta.json"), encoding="utf-8"))
    players = meta["players"]; P = len(players)
    pid = {p: i for i, p in enumerate(players)}
    coords, plies = d["coords"], d["plies"]
    y, fold = d["y"].astype(np.int64), d["fold"]
    N = len(y)
    lens = (plies > 0).sum(1)

    names, opps, years = replay_rows()
    print(f"replay rows {len(names)} vs ds {N}", flush=True)
    assert len(names) == N
    opp_i = np.array([pid.get(o, -1) for o in opps], np.int64)
    yr = np.array(years, np.int64)

    rows_l, tok_l = [], []
    for i in range(N):
        t = tok_ids(coords[i], plies[i], M, lens[i])
        if len(t):
            rows_l.append(np.full(len(t), i, np.int32)); tok_l.append(t)
    rows = np.concatenate(rows_l); toks = np.concatenate(tok_l)
    indptr = np.zeros(N + 1, np.int64); np.add.at(indptr, rows + 1, 1); indptr = np.cumsum(indptr)

    def nb_scores(f):
        tr = fold != f
        keep = tr[rows]
        C = np.bincount(y[rows[keep]] * F + toks[keep], minlength=P * F).reshape(P, F) + ALPHA
        L = np.log(C / C.sum(1, keepdims=True)).astype(np.float32)
        del C
        qi = np.flatnonzero(fold == f)
        S = np.zeros((len(qi), P), np.float32)
        for j, i in enumerate(qi):
            a, b = indptr[i], indptr[i + 1]
            if a != b:
                S[j] = L[:, toks[a:b]].sum(1)
        del L
        return qi, S

    res = {"base": [], "year": [], "opp": [], "year+opp": [], "year+opp+school": []}
    for f in range(5):
        qi, S = nb_scores(f)
        tr = fold != f
        # 训练折上的活跃区间 / 共现 / 棋院
        ymin = np.full(P, 9999); ymax = np.full(P, 0)
        for i in np.flatnonzero(tr):
            a = y[i]
            ymin[a] = min(ymin[a], yr[i]); ymax[a] = max(ymax[a], yr[i])
        co = np.zeros((P, P), np.float32)
        for i in np.flatnonzero(tr):
            if opp_i[i] >= 0:
                co[y[i], opp_i[i]] += 1
        logopp = np.log(co + 0.5) - np.log(co.sum(1, keepdims=True) + 0.5 * P)
        def names_variant(mode):
            Sx = S.copy()
            if "year" in mode:
                act = (yr[qi][:, None] >= ymin[None, :]) & (yr[qi][:, None] <= ymax[None, :])
                Sx[~act] = -1e9
            if "opp" in mode:
                add = np.zeros_like(Sx)
                m = opp_i[qi] >= 0
                add[m] = LAMBDA_OPP * logopp[:, opp_i[qi][m]].T
                Sx = Sx + add
            if "school" in mode:
                Sx = Sx
            return Sx
        for mode in res:
            Sx = names_variant(mode)
            pred = Sx.argmax(1)
            res[mode].append(float((pred == y[qi]).mean()))
        print(f"fold{f} done ({time.time()-t0:.0f}s) base {res['base'][-1]:.3f} "
              f"year {res['year'][-1]:.3f} opp {res['opp'][-1]:.3f} "
              f"y+o {res['year+opp'][-1]:.3f}", flush=True)

    out = {k: dict(mean=round(float(np.mean(v)), 4), folds=[round(x, 4) for x in v]) for k, v in res.items()}
    for k, v in out.items():
        print(f"{k:<14} top1 {100*v['mean']:.1f}%")
    json.dump(out, open(os.path.join(WORK, "e10e_prior.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
