#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E11：为「网上棋风评价」准备可比对的量化轴。

不判规则，只看着法位置分布，因此全库可跑：
  line3/line4/line5   一局里落在这几条线的比例（开局 60 手内）
  corner              四角 7x7 内的比例
  center              距边 ≥5（中腹）比例
  contact             与已有棋子相邻（≤1）的比例，含开局与全局
  spread              相邻两手之间距离的均值（大 = 走得更散）
产物 _work/style_axes.json：按棋手聚合，附样本量。
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

MIN_GAMES = 20
OPEN = 60


def main():
    acc = defaultdict(lambda: defaultdict(float))
    n_games = defaultdict(int)
    years = defaultdict(lambda: [9999, 0])
    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if not g.get("moves"):
            continue
        games.append(g)
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    print("games", len(games), flush=True)

    for k, g in enumerate(games):
        raw = mv.get(g["id"])
        if not raw:
            continue
        moves = []
        for col, pq in sgfutil.split_mv(raw):
            if len(pq) != 2:
                continue
            x, y = ord(pq[0]) - 97, ord(pq[1]) - 97
            if 0 <= x < 19 and 0 <= y < 19:
                moves.append((col == "B", x, y))
        if len(moves) < 40:
            continue
        occ = set()
        per = {}
        for side in (True, False):
            per[side] = defaultdict(float)
        last = {True: None, False: None}
        for ply, (black, x, y) in enumerate(moves, 1):
            a = per[black]
            d_edge = min(x, 18 - x, y, 18 - y)
            line = d_edge + 1
            corner = (min(x, 18 - x) <= 6 and min(y, 18 - y) <= 6)
            contact = any((x + dx, y + dy) in occ for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                          if not (dx == 0 and dy == 0))
            a["n"] += 1
            a["line%d" % line] += 1
            a["corner"] += corner
            a["center"] += (d_edge >= 5)
            a["contact"] += contact
            if ply <= OPEN:
                a["n_open"] += 1
                a["line%d_open" % line] += 1
                a["corner_open"] += corner
                a["center_open"] += (d_edge >= 5)
                a["contact_open"] += contact
            if last[black] is not None:
                px, py = last[black]
                a["spread"] += max(abs(x - px), abs(y - py))
                a["spread_n"] += 1
            last[black] = (x, y)
            occ.add((x, y))

        for side, name in ((True, g["black"]), (False, g["white"])):
            if name not in (g["black"], g["white"]):
                continue
            n_games[name] += 1
            y0 = g.get("year") or 0
            if y0:
                years[name][0] = min(years[name][0], y0)
                years[name][1] = max(years[name][1], y0)
            for kk, vv in per[side].items():
                acc[name][kk] += vv
        if k % 10000 == 0:
            print("  ", k, flush=True)

    out = {}
    for name, a in acc.items():
        if n_games[name] < MIN_GAMES:
            continue
        def r(num, den, scale=1.0):
            d = a.get(den, 0)
            return round(scale * a.get(num, 0) / d, 4) if d else None
        out[name] = dict(
            games=n_games[name], y0=years[name][0], y1=years[name][1],
            line3=r("line3_open", "n_open"), line4=r("line4_open", "n_open"),
            line5=r("line5_open", "n_open"),
            line34=r("line4_open", "n_open"),
            corner=r("corner_open", "n_open"), center=r("center_open", "n_open"),
            contact_open=r("contact_open", "n_open"), contact=r("contact", "n"),
            center_all=r("center", "n"),
            spread=r("spread", "spread_n"),
        )
    json.dump(out, open(os.path.join(WORK, "style_axes.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("players", len(out), flush=True)


if __name__ == "__main__":
    main()
