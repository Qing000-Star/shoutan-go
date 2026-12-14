#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""sgfutil.py — 从 s1 的 mv 串里稳健地切出着法。

s1 的 mv = "".join(color + value)，其中 color 可能是 B/W，也可能是 AB/AW/AE（摆子），
value 可能为空（SGF 用 B[] 表示停一手）。所以不能按 3 字符定长切，必须按 B/W 重新对齐。
"""
COLS = "ABCDEFGHJKLMNOPQRST"


def split_mv(s):
    """→ [(颜色 'B'/'W', 'qd' 或 ''), ...]，跳过 AB/AW/AE 摆子。"""
    out = []
    i, n = 0, len(s or "")
    while i < n:
        c = s[i]
        if c not in "BW":
            i += 1
            continue
        if i + 2 <= n - 1 and all("a" <= ch <= "t" for ch in s[i + 1:i + 3]):
            out.append((c, s[i + 1:i + 3]))
            i += 3
        else:
            out.append((c, ""))
            i += 1
    return out


def sgf_xy(v):
    """SGF 坐标 → (x, y)；停一手返回 None。"""
    if not v or len(v) < 2:
        return None
    x, y = ord(v[0]) - 97, ord(v[1]) - 97
    if not (0 <= x < 19 and 0 <= y < 19):
        return None
    return x, y


def to_gtp(v):
    p = sgf_xy(v)
    return None if p is None else COLS[p[0]] + str(19 - p[1])
