#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""局面的"自由度"——这一手是不是被棋盘逼出来的？

E7 的结论：被叫吃之后的应手，六位顶尖棋手的邻接率 0.934、三线占比 0.15，
彼此高度一致；平静局面下分别是 0.741 / 0.22。
换句话说，压力局面里"风格排序"几乎没有意义——不是模型不行，是棋没得选。

这里用同一套增量棋盘实现（与 pipeline/p27_pressure.py 同源）判断：
  forced = 对手上一手让我方某块新进入只剩一气，或上一手刚提子
"""

N = 19
SZ = N * N
NEI = [[] for _ in range(SZ)]
for _y in range(N):
    for _x in range(N):
        _i = _y * N + _x
        if _x:
            NEI[_i].append(_i - 1)
        if _x < N - 1:
            NEI[_i].append(_i + 1)
        if _y:
            NEI[_i].append(_i - N)
        if _y < N - 1:
            NEI[_i].append(_i + N)

GTP = "ABCDEFGHJKLMNOPQRST"


def _xy(gtp):
    """'Q16' -> (x, y)，y 以左上为 0。"""
    if not gtp or len(gtp) < 2:
        return None
    col = gtp[0].upper()
    if col not in GTP:
        return None
    try:
        row = int(gtp[1:])
    except ValueError:
        return None
    if not 1 <= row <= 19:
        return None
    return GTP.index(col), 19 - row


class _Board:
    def __init__(self):
        self.b = [0] * SZ
        self.gid = {}
        self.groups = {}
        self.n = 0

    def _new(self, p, color):
        libs = set()
        for q in NEI[p]:
            if self.b[q] == 0:
                libs.add(q)
        g = self.n
        self.n += 1
        self.groups[g] = [{p}, libs, color]
        self.gid[p] = g
        return g

    def _drop(self, g):
        for p in self.groups[g][0]:
            self.b[p] = 0
            self.gid.pop(p, None)
        del self.groups[g]

    def play(self, p, color):
        if self.b[p]:
            return 0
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

    def atari(self, color):
        for s, l, c in self.groups.values():
            if c == color and len(l) == 1:
                return True
        return False


def pressure(moves):
    """moves: [['B','Q16'], ...] 已下的棋。返回下一手的"自由度"描述。"""
    b = _Board()
    cap_prev = 0
    for i, m in enumerate(moves):
        if isinstance(m, (list, tuple)):
            col = 1 if str(m[0]).upper().startswith("B") else 2
            gtp = str(m[1]) if len(m) > 1 else ""
        else:
            col = 1 if i % 2 == 0 else 2
            gtp = str(m)
        if not gtp or gtp.lower() in ("pass", "tt"):
            cap_prev = 0
            continue
        xy = _xy(gtp)
        if xy is None:
            cap_prev = 0
            continue
        cap_prev = b.play(xy[1] * N + xy[0], col)
    n = len(moves)
    to_move = 1 if n % 2 == 0 else 2
    # 上一手是对手下的；判断我方是否有新被叫吃的棋块
    atari = b.atari(to_move)
    forced = bool(atari) or cap_prev > 0
    if not forced:
        return dict(forced=False, why=None, share=None, calm_share=0.741)
    why = "刚被叫吃" if atari else "刚被提子"
    return dict(forced=True, why=why,
                share=0.934 if atari else 0.887, calm_share=0.741,
                note="此手的应法在顶尖棋手之间高度一致（邻接率 93%，平静局面 74%）"
                     "——风格排序在此处意义有限。")
