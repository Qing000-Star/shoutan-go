#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E7：风格什么时候显形？—— 压力局面对身份度的影响

承接 E4（单手身份度 21.4% vs 随机 16.7%）。

第一版曾经用"本方有棋块只剩一气"当压力，跑出 60% —— 这是坏的度量：
职业对局里常有已死的残子长期只剩一气，那不是压力。
改成只看"刚刚发生"的战术事件：

  new_atari   对手上一手让我方某个棋块新进入只剩一气
  was_capture 对手上一手提了子
  calm        两者皆无（上一手是平静的一手）

这三种状态只用棋子推得出来，不需要引擎，也不需要用时（SGF 里没有 BL/WL）。
同时报每人在这两种局面下的行棋倾向差，看风格是否随压力漂移。
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "e7_pressure.json")

import p22_e4_identity as e4
import sgfutil

N = 19
SZ = N * N
NEI = [[] for _ in range(SZ)]
for y in range(N):
    for x in range(N):
        i = y * N + x
        if x: NEI[i].append(i - 1)
        if x < N - 1: NEI[i].append(i + 1)
        if y: NEI[i].append(i - N)
        if y < N - 1: NEI[i].append(i + N)


class FastBoard:
    """Incremental groups/liberties; validated against from-scratch flood fill."""

    def __init__(self):
        self.b = [0] * SZ
        self.gid = {}
        self.groups = {}       # gid -> [stones:set, libs:set, color]
        self.next_id = 0

    def _new(self, p, color):
        s, l = {p}, set()
        for q in NEI[p]:
            if self.b[q] == 0:
                l.add(q)
        g = self.next_id
        self.next_id += 1
        self.groups[g] = [s, l, color]
        self.gid[p] = g
        return g

    def _drop(self, g):
        for p in self.groups[g][0]:
            self.b[p] = 0
            self.gid.pop(p, None)
        del self.groups[g]

    def play(self, p, color):
        self.b[p] = color
        g = self._new(p, color)
        for q in NEI[p]:
            if self.b[q] == color and q in self.gid:
                h = self.gid[q]
                if h != g and h in self.groups:
                    s, l, _ = self.groups[h]
                    self.groups[g][0] |= s
                    self.groups[g][1] |= l
                    for z in s:
                        self.gid[z] = g
                    del self.groups[h]
        self.groups[g][1].discard(p)
        cap, seen = [], set()
        for q in NEI[p]:
            if self.b[q] and self.b[q] != color:
                h = self.gid.get(q)
                if h is None or h not in self.groups or h in seen:
                    continue
                seen.add(h)
                self.groups[h][1].discard(p)
                if not self.groups[h][1]:
                    cap.append(h)
        ncap = 0
        for h in cap:
            if h not in self.groups:
                continue
            stones = list(self.groups[h][0])
            ncap += len(stones)
            self._drop(h)
            for st in stones:
                for q in NEI[st]:
                    if self.b[q]:
                        hh = self.gid.get(q)
                        if hh is not None and hh in self.groups:
                            self.groups[hh][1].add(st)
        return ncap

    def atari_counts(self):
        """{color: number of groups with exactly 1 liberty}"""
        c = {1: 0, 2: 0}
        for s, l, col in self.groups.values():
            if len(l) == 1:
                c[col] += 1
        return c


def replay_flags(moves):
    b = FastBoard()
    out = []
    prev = None
    cap_prev = 0
    my_last = {1: 0, 2: 0}   # 我上一手落完之后，我的棋块里有几块只剩一气
    for t, (c, coord) in enumerate(moves):
        col = 1 if c == "B" else 2
        now = b.atari_counts()
        f = {"t": t, "color": c, "new_atari": 0, "was_capture": int(cap_prev > 0),
             "adj": 0, "follow": 0}
        f["new_atari"] = int(now[col] > my_last[col])
        if not coord:
            out.append(f)
            cap_prev = 0
            continue
        x, y = sgfutil.sgf_xy(coord)
        p = y * N + x
        f["adj"] = int(any(b.b[q] for q in NEI[p]))
        if prev is not None:
            f["follow"] = int(max(abs(x - prev[0]), abs(y - prev[1])) <= 1)
        prev = (x, y)
        cap_prev = b.play(p, col)
        my_last[col] = b.atari_counts()[col]
        out.append(f)
    return out


def load_rows():
    players, (P, T, PL, G) = e4.load()
    return players, P, T, PL, G, PL.astype(np.int32)


def load_mv(need):
    want = set(need)
    out = {}
    with open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d["id"] in want:
                out[d["id"]] = d.get("mv") or ""
    return out


def main():
    t0 = time.time()
    players, P, T, PL, GIDS, TT = load_rows()
    ok = T < 361
    P, T, PL, GIDS, TT = P[ok], T[ok], PL[ok], GIDS[ok], TT[ok]
    C = len(players)
    print("players %s  positions %d  games %d"
          % (players, len(T), len(set(GIDS.tolist()))), flush=True)

    need = sorted(set(GIDS.tolist()))
    MV = load_mv(need)
    flags = {}
    for i, gid in enumerate(need):
        mv = sgfutil.split_mv(MV.get(gid, ""))
        if not mv:
            continue
        try:
            fl = replay_flags(mv)
        except Exception:
            continue
        for f in fl:
            flags[(gid, f["t"])] = f
        if (i + 1) % 1000 == 0:
            print("  replayed %d/%d  %ds" % (i + 1, len(need), int(time.time() - t0)), flush=True)

    have = np.array([(g, t) in flags for g, t in zip(GIDS.tolist(), TT.tolist())])
    print("positions with board state: %d/%d (%.1f%%)  %.0fs"
          % (have.sum(), len(have), 100.0 * have.mean(), time.time() - t0), flush=True)

    P, T, PL, GIDS, TT = P[have], T[have], PL[have], GIDS[have], TT[have]
    keys = list(zip(GIDS.tolist(), TT.tolist()))
    NA = np.array([flags[k]["new_atari"] for k in keys], np.int8)
    WC = np.array([flags[k]["was_capture"] for k in keys], np.int8)
    ADJ = np.array([flags[k]["adj"] for k in keys], np.int8)
    FOL = np.array([flags[k]["follow"] for k in keys], np.int8)
    CALM = ((NA | WC) == 0).astype(np.int8)

    cell, pb = e4.cells(T, PL)
    games = np.array(sorted(set(GIDS.tolist())))
    rng = np.random.default_rng(11)
    rng.shuffle(games)
    fold_of = {g: i % e4.FOLDS for i, g in enumerate(games.tolist())}
    fold = np.array([fold_of[g] for g in GIDS.tolist()], np.int32)

    pred = np.zeros(len(P), np.int32)
    for k in range(e4.FOLDS):
        tr, te = fold != k, fold == k
        lc, lp, lpi = e4.nb_fit(cell[tr], pb[tr], P[tr], C, NC=40)
        pred[te] = (lc[:, cell[te]].T + lp[:, pb[te]].T + lpi).argmax(1)
    hit = (pred == P).astype(np.int8)

    def acc(m):
        return float(hit[m].mean()) if m.sum() else None

    def bal(m):
        vals = [float(hit[m & (P == c)].mean()) for c in range(C) if (m & (P == c)).sum()]
        return float(np.mean(vals)) if vals else None

    conds = {"全部": np.ones(len(P), bool), "平静": CALM == 1, "刚被叫吃": NA == 1,
             "刚被提子": WC == 1, "贴身跟进": FOL == 1, "另起战场": FOL == 0,
             "被叫吃却脱先": (NA == 1) & (FOL == 0), "被叫吃即应对": (NA == 1) & (FOL == 1)}
    res = {}
    for name, m in conds.items():
        m = m.astype(bool)
        a, b_ = acc(m), bal(m)
        res[name] = dict(n=int(m.sum()), share=float(m.mean()), acc=a, bal=b_,
                         lift=(a - 1.0 / C) if a is not None else None,
                         adj=float(ADJ[m].mean()), line3=float(((T[m] % 19 < 10) & (T[m] % 19 > 8)).mean()) if m.sum() else None)
        print("  %-6s n=%7d (%4.1f%%)  acc=%s  bal=%s"
              % (name, m.sum(), 100 * m.mean(),
                 "%.2f%%" % (100 * a) if a is not None else "-",
                 "%.2f%%" % (100 * b_) if b_ is not None else "-"), flush=True)

    drift = []
    for c, name in enumerate(players):
        m = P == c
        row = {"player": name}
        for cond_name, cond in (("calm", CALM == 1), ("press", (NA | WC) == 1)):
            mm = m & cond
            if mm.sum() < 100:
                row[cond_name] = None
                continue
            x, y = T[mm] % 19, T[mm] // 19
            line = np.minimum(np.minimum(x, 18 - x), np.minimum(y, 18 - y))
            row[cond_name] = dict(n=int(mm.sum()),
                                  line3=float((line == 2).mean()),
                                  line4=float((line == 3).mean()),
                                  follow=float(FOL[mm].mean()),
                                  adj=float(ADJ[mm].mean()))
        drift.append(row)
        if row.get("calm") and row.get("press"):
            print("  %-16s l3 %.3f->%.3f  l4 %.3f->%.3f  follow %.3f->%.3f  adj %.3f->%.3f"
                  % (name, row["calm"]["line3"], row["press"]["line3"],
                     row["calm"]["line4"], row["press"]["line4"],
                     row["calm"]["follow"], row["press"]["follow"],
                     row["calm"]["adj"], row["press"]["adj"]), flush=True)

    json.dump({"players": players, "n_positions": int(len(P)),
               "chance": 1.0 / C, "conditions": res, "drift": drift,
               "seconds": round(time.time() - t0, 1)},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT, flush=True)


if __name__ == "__main__":
    main()
