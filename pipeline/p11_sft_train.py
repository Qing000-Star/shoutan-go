#!/usr/bin/env python3
"""P0 · SFT 试点：策略头微调。

问题：把"棋风"当监督信号去训练，能不能让**首选着法**更像这位棋手？
（此前的结论是：只重排候选，+0.1pp；学习式形状重排，+0.9pp 但被样本量解释）

实验设计（三个模型，同一份留出集）：
  base      KataGo b18c384nbt 的 V=1 策略（零训练）
  personal  在**该棋手**训练局上微调的策略头
  pop       在**其它棋手**训练局上微调的策略头（同架构、同样本量）
留出集按"局"切分，绝不重叠。

模型（策略头）：把 362 维策略当输入特征，学一个残差
  logits = log(policy) + MLP([log(policy), legal])
最后一层零初始化 → 训练开始时严格等于 base，任何增益都来自学到的残差。

只做推理与统计，不生成"他在下棋"的表述。
"""
import argparse
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "_work")
SFT = os.path.join(WORK, "sft")


def load_npz(path):
    d = np.load(path, allow_pickle=True)
    return dict(pol=d["pol"].astype(np.float32), tgt=d["tgt"].astype(np.int64),
                ply=d["ply"].astype(np.int32), side=d["side"].astype(np.int32),
                gidx=d["gidx"].astype(np.int32), ids=d["ids"], year=d["year"])


def split_by_game(d, frac=0.2, seed=7):
    n = int(d["gidx"].max()) + 1
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    k = int(n * frac)
    val_g = set(perm[:k].tolist())
    m = np.array([g in val_g for g in d["gidx"]])
    return ~m, m, len(val_g)


def feats(d):
    """log 策略 + 合法掩码。"""
    pol = d["pol"]
    legal = (pol >= 0).astype(np.float32)
    lp = np.where(pol > 0, np.log(np.clip(pol, 1e-6, 1.0)), -12.0).astype(np.float32)
    lp = np.where(legal > 0, lp, 0.0).astype(np.float32)
    x = np.concatenate([lp, legal], axis=1)
    return x, lp, legal


def hit_stats(logits, tgt, k=(1, 3)):
    out = {}
    order = np.argsort(-logits, axis=1)
    for kk in k:
        out[f"hit{kk}"] = float((order[:, :kk] == tgt[:, None]).any(axis=1).mean())
    rank = np.empty(len(tgt))
    for i in range(len(tgt)):
        rank[i] = int(np.where(order[i] == tgt[i])[0][0]) + 1
    out["mean_rank"] = float(rank.mean())
    return out


def train_head(x, y, legal, val, epochs=14, hid=192, lr=1e-3, bs=512, seed=1, tag=""):
    import torch
    import torch.nn as nn

    torch.manual_seed(seed)
    torch.set_num_threads(max(1, (os.cpu_count() or 4) - 2))
    dev = "cpu"

    class Head(nn.Module):
        def __init__(self):
            super().__init__()
            self.fc1 = nn.Linear(x.shape[1], hid)
            self.fc2 = nn.Linear(hid, hid)
            self.fc3 = nn.Linear(hid, 362)
            nn.init.zeros_(self.fc3.weight)
            nn.init.zeros_(self.fc3.bias)

        def forward(self, xb, lp):
            h = torch.relu(self.fc1(xb))
            h = torch.relu(self.fc2(h))
            return lp + self.fc3(h)

    m = Head().to(dev)
    opt = torch.optim.Adam(m.parameters(), lr=lr)
    lossf = nn.CrossEntropyLoss()

    xt = torch.from_numpy(x)
    yt = torch.from_numpy(y)
    n = len(x)
    idx = np.arange(n)
    rng = np.random.default_rng(seed)
    t0 = time.time()
    for ep in range(1, epochs + 1):
        rng.shuffle(idx)
        tot = 0.0
        for s in range(0, n, bs):
            b = idx[s:s + bs]
            xb = xt[b]
            lp = torch.from_numpy(x[b][:, :362]).clone()
            logits = m(xb, lp) + torch.from_numpy((legal[b] - 1.0) * 1e9)
            loss = lossf(logits, yt[b])
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += float(loss) * len(b)
        if ep % 3 == 0 or ep == 1:
            print(f"  [{tag}] ep{ep} loss={tot/n:.4f} {time.time()-t0:.0f}s", flush=True)
    return m


def evaluate(m, x, legal, y, tag):
    import torch
    with torch.no_grad():
        xb = torch.from_numpy(x)
        lp = torch.from_numpy(x[:, :362]).clone()
        logits = (m(xb, lp) + torch.from_numpy((legal - 1.0) * 1e9)).numpy()
    s = hit_stats(logits, y)
    print(f"  {tag}: hit1={s['hit1']:.4f} hit3={s['hit3']:.4f} mean_rank={s['mean_rank']:.2f}",
          flush=True)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--player", default="Lee Sedol")
    ap.add_argument("--pop", default="population")
    ap.add_argument("--epochs", type=int, default=14)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    pp = os.path.join(SFT, args.player.replace(" ", "_") + ".npz")
    qp = os.path.join(SFT, args.pop + ".npz")
    if not os.path.exists(pp):
        sys.exit(f"缺少 {pp}")

    d = load_npz(pp)
    x, lp, legal = feats(d)
    tr, va, nval = split_by_game(d)
    print(f"{args.player}: {len(d['tgt'])} pos / {int(d['gidx'].max())+1} games "
          f"→ train {tr.sum()} val {va.sum()} ({nval} games)", flush=True)

    print("基线与零训练对照：")
    base = hit_stats(lp, d["tgt"])
    print(f"  base(all): hit1={base['hit1']:.4f} hit3={base['hit3']:.4f} "
          f"mean_rank={base['mean_rank']:.2f}", flush=True)
    bva = hit_stats(lp[va], d["tgt"][va])
    print(f"  base(val): hit1={bva['hit1']:.4f} hit3={bva['hit3']:.4f} "
          f"mean_rank={bva['mean_rank']:.2f}", flush=True)

    res = {"player": args.player, "n": int(len(d["tgt"])), "n_val": int(va.sum()),
           "base": bva}

    if tr.sum() > 0:
        print("训练 personal（该棋手）…", flush=True)
        m1 = train_head(x[tr], d["tgt"][tr], legal[tr], va, epochs=args.epochs, seed=args.seed,
                        tag="personal")
        res["personal"] = evaluate(m1, x[va], legal[va], d["tgt"][va], "personal(val)")

    if os.path.exists(qp):
        q = load_npz(qp)
        xq, lpq, legalq = feats(q)
        print("训练 pop（其它棋手）…", flush=True)
        m2 = train_head(xq, q["tgt"], legalq, None, epochs=args.epochs, seed=args.seed, tag="pop")
        res["pop"] = evaluate(m2, x[va], legal[va], d["tgt"][va], "pop→their val")
        pq = hit_stats(lpq, q["tgt"])
        print(f"  pop 自评(all): hit1={pq['hit1']:.4f} hit3={pq['hit3']:.4f}", flush=True)

    out = args.out or os.path.join(WORK, "sft_head.json")
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("saved", out)


if __name__ == "__main__":
    main()
