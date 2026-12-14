#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E3 升级：学习式重排 + 跨棋手对照

旧版（W4）：手工棋风项对策略先验做对数线性重排，留出集只 +0.1pp，
且"全体一个公式"，没有回答"这点增益是不是这个人的"。

新版：条件 logit 学习重排器，候选 = 策略前 8 手，按局 5 折，四组对照
  base      直接用策略首选
  generic   六人联合训练
  personal  只用本人棋局训练
  transfer  用另一位棋手训练（控制组）：若 personal ≈ transfer，增益只是样本效应

数据：`_work/sft/<player>.npz`（原始策略 pol、目标 tgt、手数 ply、局 id）
      着法历史取自 `_work/parsed.jsonl` 的 `mv`。
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

OUT = os.path.join(WORK, "e3_rerank.json")
ORDER = ["Park Jungwhan", "Ke Jie", "Shi Yue", "Lee Sedol", "Iyama Yuuta", "Gu Li"]
K = 8
NF = 10
FOLDS = 5
STAR = {(3, 15), (15, 15), (3, 3), (15, 3)}


def gtp_to_xy(g):
    """'Q16' → (x, y)，y 自上。"""
    if len(g) < 2:
        return None
    x = ord(g[0]) - 65
    try:
        r = int(g[1:])
    except ValueError:
        return None
    if not (0 <= x < 19 and 1 <= r <= 19):
        return None
    return (x, 19 - r)


def load_moves():
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    return mv


def main():
    mv = load_moves()
    players = [p for p in ORDER
               if os.path.exists(os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz"))]
    print("players:", players, flush=True)

    Xs, Ys, Gs, Ps, PLs = [], [], [], [], []
    for p in players:
        d = np.load(os.path.join(WORK, "sft", p.replace(" ", "_") + ".npz"),
                    allow_pickle=True)
        pol, tgt, ply, gidx, ids = d["pol"], d["tgt"], d["ply"], d["gidx"], d["ids"]
        per_g = {}
        for i in range(len(tgt)):
            per_g.setdefault(int(gidx[i]), []).append(i)
        nn = 0
        for gi, rows in per_g.items():
            gid = str(ids[gi])
            seq = []
            for i2, (col, pq) in enumerate(sgfutil.split_mv(mv.get(gid, ""))):
                if len(pq) == 2:
                    seq.append((ord(pq[0]) - 97, ord(pq[1]) - 97))
                else:
                    seq.append(None)
            if len(seq) < 60:
                continue
            for i in rows:
                t = int(ply[i])
                if t <= 0 or t >= len(seq):
                    continue
                row = pol[i]
                cand = np.argsort(-row)[:K]
                if len(cand) < K or row[cand[-1]] <= 0:
                    continue
                # 坐标
                cxy = [(k % 19, k // 19) for k in cand]      # idx = y*19+x
                lt = seq[t - 1] if t >= 1 else None
                open_ph = 1.0 if t < 50 else 0.0
                F = np.zeros((K, NF), np.float32)
                y = -1
                for j, ((x, yy), k) in enumerate(zip(cxy, cand)):
                    line = min(x, 18 - x, yy, 18 - yy) + 1
                    dl = 10.0 if lt is None else min(10.0, max(abs(x - lt[0]), abs(yy - lt[1])))
                    con = 1.0 if (lt is not None and dl <= 1) else 0.0
                    F[j] = [np.log(max(1e-8, row[k])), j / (K - 1.0),
                            1.0 if line == 3 else 0.0,
                            1.0 if line == 4 else 0.0,
                            1.0 if line == 5 else 0.0,
                            dl / 10.0,
                            1.0 if ((x < 7) or (x > 11)) and ((yy < 7) or (yy > 11)) else 0.0,
                            1.0 if (x, yy) in STAR else 0.0,
                            (1.0 if line == 3 else 0.0) * open_ph,
                            con * open_ph]
                    if k == int(tgt[i]):
                        y = j
                if y < 0:
                    continue
                Xs.append(F)
                Ys.append(y)
                Gs.append(gid)
                Ps.append(p)
                nn += 1
        print(f"  {p}: {nn} positions", flush=True)

    F = np.stack(Xs)
    Y = np.array(Ys)
    G = np.array(Gs)
    P = np.array(Ps)
    print(f"total {len(Y)} positions, games {len(set(G))}", flush=True)

    def fit(F, Y, epochs=300, lr=0.08, l2=1e-3):
        w = np.zeros(NF)
        m = np.zeros_like(w)
        v = np.zeros_like(w)
        b1, b2, eps = 0.9, 0.999, 1e-8
        n = len(Y)
        ar = np.arange(n)
        for ep in range(1, epochs + 1):
            s = np.einsum("nkf,f->nk", F, w)
            s -= s.max(1, keepdims=True)
            e = np.exp(s)
            p = e / e.sum(1, keepdims=True)
            d = p
            d[ar, Y] -= 1.0
            g = np.einsum("nk,nkf->f", d, F) / n + l2 * w
            m = b1 * m + (1 - b1) * g
            v = b2 * v + (1 - b2) * g * g
            w -= lr * (m / (1 - b1 ** ep)) / (np.sqrt(v / (1 - b2 ** ep)) + eps)
        return w

    def hit(F, Y, w):
        return float((np.einsum("nkf,f->nk", F, w).argmax(1) == Y).mean())

    games = np.array(sorted(set(G)))
    rng = np.random.default_rng(7)
    rng.shuffle(games)
    fold_of = {g: i % FOLDS for i, g in enumerate(games)}
    fold = np.array([fold_of[g] for g in G])
    idx_p = {p: np.where(P == p)[0] for p in players}

    res = {p: dict(base=0.0, generic=0.0, personal=0.0, transfer=0.0, n=0) for p in players}
    for k in range(FOLDS):
        tr = fold != k
        wg = fit(F[tr], Y[tr])
        for pi, p in enumerate(players):
            q = players[(pi + 1) % len(players)]
            ip = idx_p[p]
            iq = idx_p[q]
            itr = ip[fold[ip] != k]
            ite = ip[fold[ip] == k]
            jq = iq[fold[iq] != k]
            if len(itr) < 300 or len(ite) < 100 or len(jq) < 300:
                continue
            wp = fit(F[itr], Y[itr])
            wt = fit(F[jq], Y[jq])
            Fte, Yte = F[ite], Y[ite]
            res[p]["base"] += float((Fte[:, :, 0].argmax(1) == Yte).mean())
            res[p]["generic"] += hit(Fte, Yte, wg)
            res[p]["personal"] += hit(Fte, Yte, wp)
            res[p]["transfer"] += hit(Fte, Yte, wt)
            res[p]["n"] += len(ite)
        print(f"  fold {k+1}/{FOLDS}", flush=True)

    for p in players:
        for k in ("base", "generic", "personal", "transfer"):
            res[p][k] = round(res[p][k] / FOLDS, 4)
        res[p]["n"] = int(res[p]["n"] / FOLDS)
    out = dict(meta=dict(players=players, candidates=K, folds=FOLDS,
                         n_pos=int(len(Y)), feats=NF), per_player=res)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    hdr = f"\n{'player':16s} {'n':>6s} {'base':>7s} {'generic':>8s} {'personal':>9s} {'transfer':>9s} {'pers-tran':>10s}"
    print(hdr)
    agg = {k: [] for k in ("base", "generic", "personal", "transfer")}
    for p in players:
        r = res[p]
        print(f"{p:16s} {r['n']:6d} {r['base']*100:6.2f}% {r['generic']*100:7.2f}% "
              f"{r['personal']*100:8.2f}% {r['transfer']*100:8.2f}% "
              f"{(r['personal']-r['transfer'])*100:+9.2f}pp")
        for k in agg:
            agg[k].append(r[k])
    if len(players) > 1:
        print(f"{'平均':16s} {'':6s} " + " ".join(
            f"{np.mean(agg[k])*100:6.2f}%" for k in ("base", "generic", "personal", "transfer")))
    print(f"\n-> {OUT}")


if __name__ == "__main__":
    main()
