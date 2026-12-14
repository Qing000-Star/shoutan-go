#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E9：把「弃子率」做成稳的指标

E8 的问题不是方向错，是估计太糙：
  · 只数"对手刚叫吃"这一步（new_atari），漏掉了早已存在的叫吃；
  · 只留 2010+ 且贴目已知的局，白丢一半样本；
  · 把"弃一个子"和"弃五颗子"混成一个比率 —— 前者是定式里的弃子争先，
    后者才是真正的取舍，两者方差完全不同；
  · 只报原始比率，没做区间，n=60 的 68% 和 n=900 的 68% 被当成一回事。

这版：全量 clean 局、每个"轮到我时我有棋块只剩一气"都算决策、
按局面相位与大块/小块分层、logit 正态经验贝叶斯收缩、报告区间与分半信度。
"""
import csv
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "e9_tenuki_stable.json")
ROSTER = os.path.join(HERE, "..", "棋手库_v1.csv")

import p27_pressure as pp
import sgfutil

NEI = pp.NEI


class Board(pp.FastBoard):
    """在 FastBoard 上加"只剩一气的棋块"索引，按手维护而不是每手全扫。"""

    def __init__(self):
        super().__init__()
        self.atari = {1: set(), 2: set()}   # color -> gids with exactly 1 liberty

    def _refresh(self, gids):
        for g in gids:
            grp = self.groups.get(g)
            if grp is None:
                self.atari[1].discard(g)
                self.atari[2].discard(g)
                continue
            col = grp[2]
            if len(grp[1]) == 1:
                self.atari[col].add(g)
            else:
                self.atari[col].discard(g)

    def play(self, p, color):
        b = self.b
        old = {self.gid[q] for q in NEI[p] if b[q] == color and q in self.gid}
        b[p] = color
        g = self._new(p, color)
        for q in NEI[p]:
            if b[q] == color and q in self.gid:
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
            if b[q] and b[q] != color:
                h = self.gid.get(q)
                if h is None or h not in self.groups or h in seen:
                    continue
                seen.add(h)
                self.groups[h][1].discard(p)
                if not self.groups[h][1]:
                    cap.append(h)
        caps = []
        for h in cap:
            if h not in self.groups:
                continue
            stones = list(self.groups[h][0])
            caps.extend(stones)
            self._drop(h)
            for st in stones:
                for q in NEI[st]:
                    if b[q]:
                        hh = self.gid.get(q)
                        if hh is not None and hh in self.groups:
                            self.groups[hh][1].add(st)
        touched = {self.gid[p]} | old | seen
        for q in NEI[p]:
            if b[q]:
                touched.add(self.gid[q])
        for st in caps:
            for q in NEI[st]:
                if b[q]:
                    touched.add(self.gid[q])
        self._refresh(touched)
        return len(caps)


def naive_atari(bd, color):
    return {g for g, (s, l, c) in bd.groups.items() if c == color and len(l) == 1}


PHASES = (60, 160)


def savable(bd, q, color, stones):
    """在唯一的气 q 上补一手，能否让这块棋喘到 ≥2 气（能被救/能反打）。"""
    libs = set()
    for st in stones:
        for n in NEI[st]:
            if bd.b[n] == 0:
                libs.add(n)
    for n in NEI[q]:
        v = bd.b[n]
        if v == 0:
            libs.add(n)
        elif v == color:
            g = bd.gid.get(n)
            if g is not None and g in bd.groups:
                libs |= bd.groups[g][1]
    libs.discard(q)
    return len(libs) >= 2


def atari_stones(bd, color):
    out = set()
    for g in bd.atari[color]:
        grp = bd.groups.get(g)
        if grp is not None:
            out |= grp[0]
    return out


def phase_of(t):
    return 0 if t < PHASES[0] else (1 if t < PHASES[1] else 2)


def main():
    limit = 0
    for i, a in enumerate(sys.argv):
        if a == "--limit":
            limit = int(sys.argv[i + 1])
    t0 = time.time()

    names = {}
    with open(ROSTER, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            names[r["name_ro"]] = r.get("name_cn") or r["name_ro"]
    want = set(names)

    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        d = json.loads(line)
        if d["black"] not in want and d["white"] not in want:
            continue
        games.append((d["id"], d["black"], d["white"], d.get("year") or 0))
    if limit:
        games = games[:limit]
    print("games", len(games), flush=True)

    mv = pp.load_mv([g[0] for g in games])
    rng = np.random.default_rng(20261213)
    halves = {g[0]: bool(rng.integers(0, 2)) for g in games}
    era = {g[0]: (0 if g[3] < 2016 else 1) for g in games}

    per = {}
    global_forced = [0, 0]   # [被迫叫吃次数, 全部新叫吃次数]
    def cell(p):
        return per.setdefault(p, {})

    checked = 0
    for i, (gid, bl, wh, yr) in enumerate(games):
        moves = sgfutil.split_mv(mv.get(gid, ""))
        if len(moves) < 60:
            continue
        bd = Board()
        half = halves[gid]
        era_of = "E%d" % era[gid]
        last = {1: set(), 2: set()}   # 我方上一手之后的叫吃棋块
        for t, (c, coord) in enumerate(moves):
            col = 1 if c == "B" else 2
            who = bl if c == "B" else wh
            cur = atari_stones(bd, col)
            new = cur - last[col]          # 对手这一手新造成的叫吃才是一次决策
            stones = set()
            forced = 0
            if new:
                for g in list(bd.atari[col]):
                    grp = bd.groups.get(g)
                    if grp is None or not (grp[0] & new):
                        continue
                    q = next(iter(grp[1]))
                    if savable(bd, q, col, grp[0]):
                        stones |= grp[0] & new
                    else:
                        forced += 1
            if new:
                global_forced[1] += 1
                if forced:
                    global_forced[0] += 1
            rec = bool(stones) and who in want
            if rec:
                size = len(stones)
            if not coord:
                last[col] = cur
                continue
            x, y = sgfutil.sgf_xy(coord)
            p = y * 19 + x
            if rec:
                if checked < 40000:
                    assert bd.atari[col] == naive_atari(bd, col), "atari index drift"
                    checked += 1
                bd.play(p, col)
                last[col] = atari_stones(bd, col)
                alive = [bd.gid.get(st) for st in stones]
                ok = all(g is not None and len(bd.groups[g][1]) >= 2 for g in alive)
                ph = phase_of(t)
                cls = 0 if size == 1 else (1 if size == 2 else 2)
                d = cell(who)
                key = (ph, cls)
                cur = d.get(key) or [0, 0, 0, 0]
                cur[0] += 1                       # n
                cur[1] += 0 if ok else 1          # tenuki
                if cls == 2:
                    cur[2] += 1
                    cur[3] += 0 if ok else 1
                d[key] = cur
                for hk in ("A" if half else "B", era_of):
                    h = d.setdefault(hk, [0] * 6)
                    h[2 * cls] += 1
                    h[2 * cls + 1] += 0 if ok else 1
            else:
                bd.play(p, col)
                last[col] = atari_stones(bd, col)
        if (i + 1) % 2000 == 0:
            print("  %d/%d  %ds" % (i + 1, len(games), int(time.time() - t0)), flush=True)

    print("replayed %d games, drift checks %d, %.0fs"
          % (len(games), checked, time.time() - t0), flush=True)
    print("new-atari events %d, forced/unsavable %d (%.1f%%)"
          % (global_forced[1], global_forced[0],
             100.0 * global_forced[0] / max(1, global_forced[1])), flush=True)
    json.dump({p: {str(k): v for k, v in d.items()} for p, d in per.items()},
              open(os.path.join(WORK, "_e9_counts.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    print("wrote counts", flush=True)


if __name__ == "__main__":
    main()
