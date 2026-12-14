#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E11：补「战斗」轴——网上评「力战/杀手」的人，接触率其实并不高（年代一漂就糊）。

换个问法：这手棋是不是在「跟着上一手打」。
  resp1   第 i 手落在上一手 2 格内（贴身应手）的比例
  chain2  连续两手都在 2 格内（三手一处缠斗）的比例
  chain3  连续三手都在 2 格内（四手一团）的比例
真打起来的人，这三个数会明显高一截；喜欢转身/转换的人则低。
产物 _work/style_fight.json（按罗马名字聚合）。
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402

OPEN = 80
OUT = "style_fight.json"


def main():
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]
    acc = defaultdict(lambda: defaultdict(float))
    cnt = defaultdict(int)
    ng = defaultdict(int)
    years = defaultdict(lambda: [9999, 0])
    n = 0
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if not g.get("moves"):
            continue
        raw = mv.get(g["id"])
        if not raw:
            continue
        moves = []
        for col, pq in sgfutil.split_mv(raw):
            if len(pq) != 2:
                continue
            x, y = ord(pq[0]) - 97, ord(pq[1]) - 97
            if 0 <= x < 19 and 0 <= y < 19:
                moves.append((col, x, y))
        if len(moves) < 40:
            continue
        n += 1
        who = {"B": g["black"], "W": g["white"]}
        for name in who.values():
            ng[name] += 1
            years[name][0] = min(years[name][0], g["year"] or 9999)
            years[name][1] = max(years[name][1], g["year"])
        usable = moves[:OPEN]
        for i in range(1, len(usable)):
            c0, x0, y0 = usable[i - 1]
            c1, x1, y1 = usable[i]
            if c0 == c1:
                continue
            d = max(abs(x1 - x0), abs(y1 - y0))
            a = acc[who[c1]]
            a["n"] += 1
            if d <= 2:
                a["resp1"] += 1
            if i >= 2:
                _, x2, y2 = usable[i - 2]
                a["n2"] += 1
                if d <= 2 and max(abs(x1 - x2), abs(y1 - y2)) <= 2:
                    a["chain2"] += 1
            if i >= 3:
                _, x2, y2 = usable[i - 2]
                _, x3, y3 = usable[i - 3]
                a["n3"] += 1
                if d <= 2 and max(abs(x1 - x2), abs(y1 - y2)) <= 2 and max(abs(x2 - x3), abs(y2 - y3)) <= 2:
                    a["chain3"] += 1
        if n % 10000 == 0:
            print("  games", n, flush=True)

    out = {}
    for name, a in acc.items():
        if ng[name] < 20 or a["n"] < 400:
            continue
        out[name] = dict(games=ng[name], y0=years[name][0], y1=years[name][1],
                         resp1=100 * a["resp1"] / a["n"],
                         chain2=100 * a["chain2"] / max(a["n2"], 1),
                         chain3=100 * a["chain3"] / max(a["n3"], 1),
                         n=int(a["n"]))
    json.dump(out, open(os.path.join(WORK, OUT), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("players", len(out))


if __name__ == "__main__":
    import sys
    if "--open" in sys.argv:
        OPEN = int(sys.argv[sys.argv.index("--open") + 1])
    if "--out" in sys.argv:
        OUT = sys.argv[sys.argv.index("--out") + 1]
    main()
