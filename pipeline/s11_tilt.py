# -*- coding: utf-8 -*-
"""学习式棋风重排（SFT 之前的前置实验）。

问题：手工设定的"线位/落点"重排在留出集上没有增益，那么
"棋风"里到底有没有可学的、能改变排序的信号？

做法：在引擎策略先验上叠一个**按棋手学到的形状偏好**
    score(m) = log π(m) + w_player · f(m)
f 只用盘面局部形状（不碰棋手自己的统计量，避免自证）：
  线位 one-hot、八邻己/敌子数、离边距离、距上一手、距天元、手数阶段。

拟合：softmax 交叉熵 + ridge（w_player 向全局 w 收缩）。
评估：与 s8 同一套留出口径（crc32(gid)%10==0），比 base / 全局 w / 每人 w。

用法： python pipeline/s11_tilt.py [--sub 3] [--iters 120] [--limit N]
产物： _work/tilt.json
"""
import argparse
import json
import os
import sys
import zlib
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sgfutil import split_mv, to_gtp  # noqa: E402
import s6_annotate as s6  # noqa: E402

WORK = s6.WORK
NF = 8   # 特征维数
KMAX = 9 # 候选数上限：引擎前 8 + 实战着手（若不在前 8）

COLS = "ABCDEFGHJKLMNOPQRST"


def to_xy(g):
    """GTP -> (x, y)；y=0 在最上面。"""
    if not g:
        return None
    x = COLS.find(g[0].upper())
    if x < 0:
        return None
    try:
        n = int(g[1:])
    except ValueError:
        return None
    if not 1 <= n <= 19:
        return None
    return x, 19 - n


def load_games():
    """gid -> (黑名, 白名)；gid -> 着手坐标序列。"""
    who, mvs = {}, {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        who[g["id"]] = (g.get("black") or "", g.get("white") or "")
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        seq = [to_xy(to_gtp(v)) for _, v in split_mv(r.get("mv") or "")]
        mvs[r["id"]] = seq
    return who, mvs


def group_positions():
    """按局分组读标注（文件本就按局顺序写）。"""
    cur, buf = None, []
    for line in open(os.path.join(WORK, "annot_M_v1.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        if r["g"] != cur:
            if buf:
                yield cur, buf
            cur, buf = r["g"], []
        buf.append(r)
    if buf:
        yield cur, buf


def feats(B, x, y, lx, ly, t):
    """候选点 (x,y) 的盘面形状特征；B 是 19x19 的 int8 盘面。

    传 t 只为判断该谁下；没有用任何棋手自身统计量，避免用被预测量自证。
    """
    f = np.zeros(NF, dtype=np.float32)
    dx, dy = min(x, 18 - x), min(y, 18 - y)
    line = min(dx, dy) + 1
    if line == 3:
        f[0] = 1.0
    elif line == 4:
        f[1] = 1.0
    elif line == 5:
        f[2] = 1.0
    own = opp = 0
    for ax in (x - 1, x, x + 1):
        if ax < 0 or ax > 18:
            continue
        for ay in (y - 1, y, y + 1):
            if ay < 0 or ay > 18 or (ax == x and ay == y):
                continue
            v = B[ay, ax]
            if v > 0:
                own += 1
            elif v < 0:
                opp += 1
    turn = 1 if t % 2 == 0 else -1
    f[3] = (own if turn > 0 else opp) / 4.0
    f[4] = (opp if turn > 0 else own) / 4.0
    f[5] = (dx + dy) / 9.0
    if lx is not None:
        f[6] = np.exp(-max(abs(x - lx), abs(y - ly)) / 2.5)
    f[7] = np.exp(-max(abs(x - 9), abs(y - 9)) / 6.0)
    return f


def build(who, mvs, sub, limit):
    """返回 X[P,K,NF], LP[P,K], Y[P], pid[P], is_hold[P]。"""
    X, LP, Y, PID, HOLD = [], [], [], [], []
    npos = ngame = 0
    for gid, rows in group_positions():
        if limit and ngame >= limit:
            break
        if gid not in who:
            continue
        seq = mvs.get(gid) or []
        if not seq:
            continue
        rows.sort(key=lambda r: r["t"])
        B = np.zeros((19, 19), dtype=np.int8)
        cur_t, lx, ly = 0, None, None
        name_b, name_w = who[gid]
        hold = (zlib.crc32(str(gid).encode()) % 10) == 0
        for r in rows:
            t = r["t"]
            if t < cur_t or t >= len(seq):
                continue
            # 回放盘面到第 t 手之前
            while cur_t < t:
                mv = seq[cur_t]
                if mv is not None:
                    x0, y0 = mv
                    B[y0, x0] = 1 if cur_t % 2 == 0 else -1
                    lx, ly = x0, y0
                cur_t += 1
            if (ngame % sub) != 0:
                continue
            tops = []
            for mv, pr in r["top"]:
                xy = to_xy(mv)
                if xy is None:
                    continue
                tops.append((mv, float(pr), xy))
            if len(tops) < 3:
                continue
            pv = r["pv"]
            if pv not in [m for m, _, _ in tops]:
                pv_xy = to_xy(pv)
                if pv_xy is None:
                    continue
                tops.append((pv, min(p for _, p, _ in tops) * 0.4, pv_xy))
            tops = tops[:KMAX]
            K = len(tops)
            xa = np.zeros((KMAX, NF), dtype=np.float32)
            lpa = np.full(KMAX, -30.0, dtype=np.float32)   # 空位：概率≈0
            for k, (mv, pr, xy) in enumerate(tops):
                xa[k] = feats(B, xy[0], xy[1], lx, ly, t)
                lpa[k] = np.log(max(pr, 1e-6))
            X.append(xa)
            LP.append(lpa)
            Y.append([m for m, _, _ in tops].index(pv))
            PID.append(name_b if t % 2 == 0 else name_w)
            HOLD.append(hold)
            npos += 1
        ngame += 1
    return (np.stack(X), np.stack(LP), np.array(Y),
            np.array(PID, dtype=object), np.array(HOLD))


def softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def fit(X, LP, Y, iters=120, lr=0.05, lam=1e-3, w0=None):
    """score = LP + X·w，按 softmax 交叉熵拟合 w。"""
    n = X.shape[0]
    w = np.zeros(NF, dtype=np.float32) if w0 is None else w0.astype(np.float32).copy()
    m = np.zeros_like(w)
    v = np.zeros_like(w)
    idx = np.arange(n)
    rows = np.arange(X.shape[1])
    for it in range(1, iters + 1):
        Z = LP + np.einsum("pkf,f->pk", X, w)
        P = softmax(Z)
        P[idx, Y] -= 1.0                     # dL/dZ
        g = np.einsum("pk,pkf->f", P, X) / n + lam * w
        m = 0.9 * m + 0.1 * g
        v = 0.999 * v + 0.001 * g * g
        mh = m / (1 - 0.9 ** it)
        vh = v / (1 - 0.999 ** it)
        w -= lr * mh / (np.sqrt(vh) + 1e-8)
    return w


def hit(X, LP, Y, w=None):
    Z = LP if w is None else LP + np.einsum("pkf,f->pk", X, w)
    pred = Z.argmax(axis=1)
    return float((pred == Y).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sub", type=int, default=3, help="每 N 局取一局（控制内存）")
    ap.add_argument("--iters", type=int, default=120)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    who, mvs = load_games()
    X, LP, Y, PID, HOLD = build(who, mvs, a.sub, a.limit)
    tr, te = ~HOLD, HOLD
    print(f"positions={len(Y)} train={tr.sum()} holdout={te.sum()} "
          f"players={len(set(PID))}")

    base_tr = hit(X[tr], LP[tr], Y[tr])
    base_te = hit(X[te], LP[te], Y[te])
    print(f"base  train={base_tr:.4f} holdout={base_te:.4f}")

    wg = fit(X[tr], LP[tr], Y[tr], iters=a.iters)
    print("global w:", np.round(wg, 3).tolist())
    print(f"global train={hit(X[tr], LP[tr], Y[tr], wg):.4f} "
          f"holdout={hit(X[te], LP[te], Y[te], wg):.4f}")

    # 每人：从全局 w 出发，用他自己的训练局面继续拟合（权重靠 ridge 拉回全局）
    P = {}
    idx_tr = np.where(tr)[0]
    by = defaultdict(list)
    for i in idx_tr:
        by[PID[i]].append(i)
    for name, ids in by.items():
        if len(ids) < 60:
            continue
        ids = np.array(ids)
        wy = fit(X[ids], LP[ids], Y[ids], iters=a.iters, lr=0.03, lam=5e-3, w0=wg)
        P[name] = wy
    print(f"per-player fitted: {len(P)}")

    per_tr = hit_per(X[tr], LP[tr], Y[tr], PID[tr], P, wg)
    per_te = hit_per(X[te], LP[te], Y[te], PID[te], P, wg)
    print(f"per-player train={per_tr:.4f} holdout={per_te:.4f}")

    # 只看"样本够厚"的棋手，避免小样本稀释
    keep = set(n for n, ids in by.items() if len(ids) >= 300)
    mask = np.array([p in keep for p in PID[te]])
    if mask.sum():
        print(f"  其中厚样本棋手（≥300 局局面）n={mask.sum()} "
              f"base={hit(X[te][mask], LP[te][mask], Y[te][mask]):.4f} "
              f"per={hit_per(X[te][mask], LP[te][mask], Y[te][mask], PID[te][mask], P, wg):.4f}")

    # 与 s8 同口径：只统计"实战着手在引擎前 8 内"的局面（s8 的 hit1 就是按这个算的）
    m8 = Y < 8
    te8 = te & m8
    if te8.sum():
        b8 = hit(X[te8], LP[te8], Y[te8])
        g8 = hit(X[te8], LP[te8], Y[te8], wg)
        p8 = hit_per(X[te8], LP[te8], Y[te8], PID[te8], P, wg)
        print(f"  仅前8内 n={te8.sum()} base={b8:.4f} global={g8:.4f} "
              f"per={p8:.4f} (+{100*(g8-b8):.2f}pp)")

    np.savez(os.path.join(WORK, "tilt_arrays.npz"), X=X, LP=LP, Y=Y,
             PID=PID.astype(str), HOLD=HOLD)

    doc = dict(
        note=("在引擎策略先验上叠加按棋手学习的盘面形状偏好。特征不含棋手自身统计量，"
              "只含线位、邻子、距边、距上一手、距天元、手数阶段，用来判断"
              "“棋风有无可学的排序信号”。"),
        n=int(len(Y)), n_train=int(tr.sum()), n_holdout=int(te.sum()),
        players=int(len(set(PID))), players_fitted=len(P),
        base=dict(train=round(base_tr, 4), holdout=round(base_te, 4)),
        global_w=dict(train=round(hit(X[tr], LP[tr], Y[tr], wg), 4),
                      holdout=round(hit(X[te], LP[te], Y[te], wg), 4),
                      w=[round(float(v), 3) for v in wg]),
        per_player=dict(train=round(per_tr, 4), holdout=round(per_te, 4)),
        features=["line3", "line4", "line5", "adj_own", "adj_opp",
                  "dist_edge", "near_last", "near_center"],
    )
    out = os.path.join(WORK, "tilt.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print(f"-> {out}")


def hit_per(X, LP, Y, PID, P, wg):
    Z = LP + np.einsum("pkf,f->pk", X, wg)
    for name, w in P.items():
        m = PID == name
        if m.any():
            Z[m] = LP[m] + np.einsum("pkf,f->pk", X[m], w)
    return float((Z.argmax(axis=1) == Y).mean())


if __name__ == "__main__":
    main()
