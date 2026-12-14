#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SFT 试点 · 纯 NumPy 风格头（零依赖）

要回答的问题：棋风信号能不能从"排序偏好"变成"生成偏好"——
即在 KataGo 策略之上加一个极小可学习改动，本人棋局上训练的头，
能否比"在别人棋局上训练的、同样架构同样数据量的头"更懂这位棋手。

三个模型，同一个留出集：
  base      : KataGo b18c384nbt V=1 的原始策略（不训练）
  personal  : 本人 80% 棋局上训练的头
  pop       : 其它棋手 80% 棋局上训练的头（同样本量，排除本人）

头：logits = log p + MLP([log p, 合法掩码])，末层零初始化 → 起点严格等于 base。
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
SFT = os.path.join(WORK, "sft")
OUT = os.path.join(WORK, "sft_head_np.json")

PASS_IDX = 361
D_HID = 256


# ---------------------------------------------------------------- 数据
def load(name):
    path = os.path.join(SFT, name + ".npz")
    z = np.load(path)
    return {k: z[k] for k in z.files}


def split_by_game(d, test_frac=0.2, val_frac=0.0, seed=7):
    """按局切分：同一局的局面只会出现在一侧。返回 (train, val, test) 三个布尔掩码。"""
    games = np.unique(d["gidx"]).copy()
    rng = np.random.default_rng(seed)
    rng.shuffle(games)
    n_test = max(1, int(len(games) * test_frac))
    n_val = max(1, int(len(games) * val_frac)) if val_frac > 0 else 0
    te = set(games[:n_test].tolist())
    va = set(games[n_test:n_test + n_val].tolist())
    g = d["gidx"]
    mt = np.array([int(x) in te for x in g])
    mv = np.array([int(x) in va for x in g])
    return ~(mt | mv), mv, mt


def feats(d, idx=None):
    """pol 是原始概率（-1 = 不可下）。特征用 log 概率，非法点为 -18.42。"""
    p = (d["pol"] if idx is None else d["pol"][idx]).astype(np.float32)
    legal = (p > 0).astype(np.float32)
    legal[:, PASS_IDX] = 0.0
    logp = np.log(np.maximum(p, 1e-8))
    X = np.concatenate([logp, legal], axis=1)
    return X, legal, logp


# ---------------------------------------------------------------- 头
class Head:
    def __init__(self, din, dout=362, dh=D_HID, seed=0):
        rng = np.random.default_rng(seed)
        self.W1 = (rng.standard_normal((din, dh)) * 0.01).astype(np.float32)
        self.b1 = np.zeros(dh, np.float32)
        self.W2 = np.zeros((dh, dout), np.float32)   # 零初始化：起点 = base
        self.b2 = np.zeros(dout, np.float32)
        self.ps = [self.W1, self.b1, self.W2, self.b2]
        self.m = [np.zeros_like(p) for p in self.ps]
        self.v = [np.zeros_like(p) for p in self.ps]
        self.t = 0

    def forward(self, X):
        """logits = log p（X 的前 362 列）+ 残差头。零初始化时严格等于 base。"""
        Z = X @ self.W1 + self.b1
        H = np.maximum(Z, 0.0)
        return X[:, :362] + H @ self.W2 + self.b2, H

    def adam(self, grads, lr=2e-3, b1=0.9, b2=0.999, eps=1e-8):
        self.t += 1
        for p, g, m, v in zip(self.ps, grads, self.m, self.v):
            m *= b1
            m += (1 - b1) * g
            v *= b2
            v += (1 - b2) * g * g
            mh = m / (1 - b1 ** self.t)
            vh = v / (1 - b2 ** self.t)
            p -= lr * mh / (np.sqrt(vh) + eps)


def masked(L, legal):
    return L + (1.0 - legal) * -1e9


def train_head(X, y, legal, epochs=10, bs=512, lr=2e-3, wd=1e-4, seed=0, verbose=True,
               Xv=None, yv=None, Lv=None, patience=4):
    head = Head(X.shape[1], seed=seed)
    n = len(y)
    rng = np.random.default_rng(seed)
    best, best_ep, wait = 1e9, 0, 0
    for ep in range(epochs):
        perm = rng.permutation(n)
        tot = 0.0
        for i in range(0, n, bs):
            b = perm[i:i + bs]
            L, H = head.forward(X[b])
            L = masked(L, legal[b])
            L -= L.max(1, keepdims=True)
            P = np.exp(L)
            P /= P.sum(1, keepdims=True)
            yy = y[b]
            tot += float(-np.log(P[np.arange(len(b)), yy] + 1e-12).sum())
            d = P.copy()
            d[np.arange(len(b)), yy] -= 1.0
            d /= len(b)
            gW2 = H.T @ d + wd * head.W2
            gb2 = d.sum(0)
            dZ = (d @ head.W2.T) * (H > 0)
            gW1 = X[b].T @ dZ + wd * head.W1
            gb1 = dZ.sum(0)
            head.adam([gW1, gb1, gW2, gb2], lr)
        if Xv is not None and ep >= 4:
            r = evaluate(masked(head.forward(Xv)[0], Lv), yv, Lv)
            vl = -r["hit1"]
            if vl < best - 1e-5:
                best, best_ep, wait = vl, ep, 0
            else:
                wait += 1
        if verbose and (ep + 1) % 2 == 0:
            print(f"    ep{ep+1} loss={tot/n:.4f}", flush=True)
        if Xv is not None and wait >= patience:
            print(f"    早停于 ep{ep+1}（val hit1 {(-best)*100:.1f}%，最佳 ep{best_ep+1}）", flush=True)
            break
    return head


# ---------------------------------------------------------------- 评估
def ranks_of(L, y):
    L = np.array(L, np.float32, copy=True)
    L[:, PASS_IDX] = -1e9
    order = np.argsort(-L, axis=1)
    pos_of = np.empty(len(y), np.float32)
    for i, yy in enumerate(y):
        w = np.where(order[i] == yy)[0]
        pos_of[i] = (w[0] + 1) if len(w) else 999
    return pos_of


def paired(a_ranks, b_ranks, name_a="head", name_b="base"):
    """配对比较：同一局面下两者的命中差与不一致对（McNemar）。"""
    a1 = a_ranks <= 1
    b1 = b_ranks <= 1
    d = float(a1.mean() - b1.mean())
    diff = a1.astype(np.float32) - b1.astype(np.float32)
    se = float(diff.std(ddof=1) / np.sqrt(len(diff)))
    n01 = int((a1 & ~b1).sum())
    n10 = int((~a1 & b1).sum())
    return dict(delta=round(d, 4), se=round(se, 4),
                z=round(d / se, 2) if se > 0 else None,
                head_only=n01, base_only=n10)


def evaluate(L, y, mask, k=(1, 3, 10), cap=30.0):
    """L: (N,362) 已掩码的 logits。返回命中率与真实着法名次。"""
    L = np.array(L, np.float32, copy=True)
    L[:, PASS_IDX] = -1e9
    order = np.argsort(-L, axis=1)
    ranks = np.empty(len(y), np.float32)
    for i, yy in enumerate(y):
        pos = np.where(order[i] == yy)[0]
        ranks[i] = (pos[0] + 1) if len(pos) else 999
    out = dict(n=int(len(y)), mean_rank=float(np.minimum(ranks, cap).mean()),
               ranks=ranks)
    for n in k:
        out[f"hit{n}"] = float((ranks <= n).mean())
    return out


def top1_diff(La, Lb):
    a = np.argmax(La, 1)
    b = np.argmax(Lb, 1)
    return float((a != b).mean())


def main():
    t0 = time.time()
    per = load("Lee_Sedol")
    pop = load("population")
    print(f"personal {len(per['tgt'])} pos / {len(np.unique(per['gidx']))} games", flush=True)
    print(f"population {len(pop['tgt'])} pos / {len(np.unique(pop['gidx']))} games", flush=True)

    ptr, pva, pte = split_by_game(per, 0.2, 0.1)
    qtr, qva, qte = split_by_game(pop, 0.2, 0.1)

    Xp_tr, Lp_tr, logp_tr = feats(per, ptr)
    Xp_va, Lp_va, logp_va = feats(per, pva)
    Xp_te, Lp_te, logp_te = feats(per, pte)
    Xq_tr, Lq_tr, logq_tr = feats(pop, qtr)
    Xq_va, Lq_va, logq_va = feats(pop, qva)
    Xq_te, Lq_te, logq_te = feats(pop, qte)
    yp_tr, yp_va, yp_te = (per["tgt"][m].astype(np.int64) for m in (ptr, pva, pte))
    yq_tr, yq_va, yq_te = (pop["tgt"][m].astype(np.int64) for m in (qtr, qva, qte))
    print(f"split: personal tr/va/te = {len(yp_tr)}/{len(yp_va)}/{len(yp_te)}"
          f" · population {len(yq_tr)}/{len(yq_va)}/{len(yq_te)}", flush=True)

    n = min(len(yp_tr), len(yq_tr))
    rng = np.random.default_rng(11)
    ap = rng.permutation(len(yp_tr))[:n]
    aq = rng.permutation(len(yq_tr))[:n]

    print(f"\n[1] 训练 personal 头（{n} 局面，早停看本人验证集）", flush=True)
    h_p = train_head(Xp_tr[ap], yp_tr[ap], Lp_tr[ap],
                     Xv=Xp_va, yv=yp_va, Lv=Lp_va, epochs=40)
    print(f"[2] 训练 pop 头（{n} 局面，早停看他人验证集）", flush=True)
    h_q = train_head(Xq_tr[aq], yq_tr[aq], Lq_tr[aq],
                     Xv=Xq_va, yv=yq_va, Lv=Lq_va, epochs=40)

    res = {}
    for tag, y, logp, legal in (("LS", yp_te, logp_te, Lp_te),
                                ("POP", yq_te, logq_te, Lq_te)):
        Xz = np.concatenate([logp, legal], 1)
        r_base = evaluate(logp, y, legal)
        r_p = evaluate(masked(h_p.forward(Xz)[0], legal), y, legal)
        r_q = evaluate(masked(h_q.forward(Xz)[0], legal), y, legal)
        r = dict(n=int(len(y)), base=r_base, personal_head=r_p, pop_head=r_q,
                 paired_personal_vs_base=paired(r_p["ranks"], r_base["ranks"]),
                 paired_pop_vs_base=paired(r_q["ranks"], r_base["ranks"]),
                 paired_personal_vs_pop=paired(r_p["ranks"], r_q["ranks"]),
                 top1_diff_personal_vs_base=top1_diff(
                     h_p.forward(Xz)[0], np.where(legal > 0, logp, -1e9)),
                 top1_diff_personal_vs_pop=top1_diff(
                     h_p.forward(Xz)[0], h_q.forward(Xz)[0]))
        res[tag] = r
        print(f"\n[{tag}] n={r['n']}  真实着法命中率")
        for k in ("base", "personal_head", "pop_head"):
            m = r[k]
            print(f"  {k:14s} hit1 {m['hit1']*100:5.1f}%  hit3 {m['hit3']*100:5.1f}%  "
                  f"hit10 {m['hit10']*100:5.1f}%  rank {m['mean_rank']:.2f}")
        for k in ("paired_personal_vs_base", "paired_pop_vs_base", "paired_personal_vs_pop"):
            q = r[k]
            print(f"  {k:26s} {q['delta']*100:+6.2f}pp  se {q['se']*100:.2f}  "
                  f"z {q['z']}  仅前 {q['head_only']} / 仅后 {q['base_only']}")
        print(f"  top1 改变率: personal vs base {r['top1_diff_personal_vs_base']*100:.1f}%"
              f" · personal vs pop {r['top1_diff_personal_vs_pop']*100:.1f}%")

    for tag in res:
        for k in ("base", "personal_head", "pop_head"):
            res[tag][k].pop("ranks", None)
    meta = dict(mode="numpy", hid=D_HID, train_n=int(n),
                games=dict(personal=int(len(np.unique(per["gidx"]))),
                           population=int(len(np.unique(pop["gidx"])))),
                seconds=round(time.time() - t0, 1))
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(dict(meta=meta, results=res), f, ensure_ascii=False, indent=2)
    print(f"\n-> {OUT}  ({meta['seconds']}s)")


if __name__ == "__main__":
    main()
