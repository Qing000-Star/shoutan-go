#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10 第一步：把「一局里某一方的着手序列」抽成可训练的表征。

每局产生两行（黑、白），每行只保留该棋手自己的着法：
  coords[i] = 该棋手第 i 手落点（0–360，跳过停一手）
  plies[i]  = 该手在全局的手数（1 起）
另外算 13 个手工特征（与 E2 同族，但只看本人着法）。

产物 _work/id_ds.npz + _work/id_ds.meta.json。
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

M = 150          # 每人最多保留多少手
MIN_GAMES = 40   # 进队列的门槛（每方都算一局）
YEAR = 2010
NAN = np.nan


def hand_feats(coords, plies):
    """只看本人着法的 13 项特征。coords: (n,) 落点；plies: (n,) 手数。"""
    n = len(coords)
    if n < 10:
        return None
    x = coords // 19
    y = coords % 19
    small = np.minimum(np.minimum(x, 18 - x), np.minimum(y, 18 - y))
    line = small + 1
    idx = np.arange(n)
    ph0, ph1 = plies <= 50, (plies > 50) & (plies <= 150)
    d = np.full(n, np.nan)
    d[1:] = np.abs(np.stack([x[1:] - x[:-1], y[1:] - y[:-1]], 1)).max(1)
    contact = float(np.mean(d[1:] <= 1)) if n > 1 else NAN
    d60 = d[:60]
    tenuki = float(np.nanmean((d60 >= 5))) if np.any(~np.isnan(d60)) else NAN
    near = np.full(n, np.inf)
    for k in range(1, min(31, n)):
        dd = np.abs(np.stack([x[k:] - x[:-k], y[k:] - y[:-k]], 1)).max(1)
        near[k:] = np.minimum(near[k:], dd)
    near_v = float(np.mean(near[np.isfinite(near)])) if np.any(np.isfinite(near)) else NAN
    in_corner = ((x < 7) | (x > 11)) & ((y < 7) | (y > 11))
    corner = float(in_corner.mean())
    q = np.where(in_corner, (x > 9).astype(int) * 2 + (y > 9).astype(int), -1)[:20]
    q = q[q >= 0]
    if len(q):
        p4 = np.bincount(q, minlength=4) / len(q)
        cent = -float(np.sum(p4 * np.log(p4 + 1e-12)))
    else:
        cent = NAN

    def lr(ph, ln):
        t = ph.sum()
        return float(((line == ln) & ph).sum() / t) if t else NAN

    star = 1.0 if (x[0], y[0]) in ((3, 15), (15, 15), (3, 3), (15, 3)) else 0.0
    return [float((line == 3).mean()), float((line == 4).mean()), float((line == 5).mean()),
            contact, tenuki, near_v, corner, cent,
            lr(ph0, 3), lr(ph0, 4), lr(ph1, 3), lr(ph1, 4), star]


def main():
    t0 = time.time()
    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if (g.get("year") or 0) < YEAR:
            continue
        if not (60 <= (g.get("moves") or 0) <= 400):
            continue
        games.append(g)
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    print(f"games {len(games)}  ({time.time()-t0:.0f}s)", flush=True)

    # 队列：按「出现局数」筛
    cnt = {}
    for g in games:
        for p in (g["black"], g["white"]):
            cnt[p] = cnt.get(p, 0) + 1
    players = sorted(p for p, c in cnt.items() if c >= MIN_GAMES)
    pid = {p: i for i, p in enumerate(players)}
    print(f"players ≥{MIN_GAMES}: {len(players)}  ({time.time()-t0:.0f}s)", flush=True)

    coords_l, plies_l, labels, gids, feats_l = [], [], [], [], []
    for g in games:
        raw = mv.get(g["id"])
        if not raw:
            continue
        seq = {0: [], 1: []}   # 0 黑 1 白
        for ply, (col, pq) in enumerate(sgfutil.split_mv(raw), 1):
            if len(pq) != 2:
                continue
            x, y = ord(pq[0]) - 97, ord(pq[1]) - 97
            if not (0 <= x < 19 and 0 <= y < 19):
                continue
            seq[0 if col == "B" else 1].append((ply, x * 19 + y))
        gid = abs(hash(g["id"])) % (1 << 30)
        for side, name in ((0, g["black"]), (1, g["white"])):
            if name not in pid:
                continue
            s = seq[side][:M]
            if len(s) < 10:
                continue
            pl = np.array([a for a, _ in s], dtype=np.int16)
            co = np.array([b for _, b in s], dtype=np.int16)
            f = hand_feats(co.astype(np.int32), pl.astype(np.int32))
            if f is None:
                continue
            coords_l.append(co)
            plies_l.append(pl)
            feats_l.append(f)
            labels.append(pid[name])
            gids.append(gid)
        if len(labels) % 20000 == 0 and labels:
            print(f"  rows {len(labels)}  ({time.time()-t0:.0f}s)", flush=True)

    N = len(labels)
    coords = np.full((N, M), -1, dtype=np.int16)
    plies = np.zeros((N, M), dtype=np.int16)
    for i, (co, pl) in enumerate(zip(coords_l, plies_l)):
        coords[i, :len(co)] = co
        plies[i, :len(pl)] = pl
    X = np.array(feats_l, dtype=np.float32)
    lab = np.array(labels, dtype=np.int32)
    gid_a = np.array(gids, dtype=np.int64)
    fold = (gid_a % 5).astype(np.int8)

    np.savez_compressed(os.path.join(WORK, "id_ds.npz"),
                        coords=coords, plies=plies, X=X, y=lab, fold=fold, gid=gid_a)
    meta = dict(players=players, n=N, m=M, min_games=MIN_GAMES, year=YEAR,
                games=len(games), seconds=round(time.time() - t0, 1),
                feat_names=["line3", "line4", "line5", "contact", "tenuki", "near",
                            "corner", "cent", "open_line3", "open_line4",
                            "mid_line3", "mid_line4", "star_first"])
    json.dump(meta, open(os.path.join(WORK, "id_ds.meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"rows {N}  players {len(players)}  X {X.shape}  ({time.time()-t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
