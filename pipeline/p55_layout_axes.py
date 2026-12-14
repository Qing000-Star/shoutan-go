#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E16：布局口味 —— 星 / 小目 / 三三 / 目外 / 高目 的使用率。

风格里最古老也最硬的一条线：你开局把子放在角上的哪个点。
昭和棋士多小目，中国流与韩国流多星位，治勋爱三三——这些说法都能被直接计数，
而且计数的事件量极大（每人几百个角部着手），信度天然比「攻击」这类结果量高。

量的是每人**自己**在前 12 手里的角部着点类型分布（不区分执黑执白），
外加执黑第一手的落点（最能看流派的单点）。

产物 _work/layout_axes.json、_work/e16_layout_games.jsonl
"""
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
from p46_thick import coords, N  # noqa: E402

FIRST_N = 12
MIN_CORNER = 120     # 累计角部着手数门槛
MIN_GAMES = 10

CORNERS = ((0, 0), (N - 1, 0), (0, N - 1), (N - 1, N - 1))
TYPE_BY_D = {
    (3, 3): "star",
    (2, 3): "komoku", (3, 2): "komoku",
    (2, 2): "sansan",
    (2, 4): "mokuhazushi", (4, 2): "mokuhazushi",
    (3, 4): "takamoku", (4, 3): "takamoku",
}
KINDS = ("star", "komoku", "sansan", "mokuhazushi", "takamoku", "other")


def corner_type(p):
    x, y = p % N, p // N
    best, bd = None, 99
    for cx, cy in CORNERS:
        dx, dy = abs(x - cx), abs(y - cy)
        if dx < 6 and dy < 6 and dx + dy < bd:
            best, bd = (dx, dy), dx + dy
    if best is None:
        return None, None
    corner = CORNERS.index(
        min(CORNERS, key=lambda c: abs(x - c[0]) + abs(y - c[1])))
    return corner, TYPE_BY_D.get(best, "other")


def main():
    meta = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if (g.get("size") or 19) != 19:
            continue
        meta[g["id"]] = g
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]

    acc = defaultdict(lambda: Counter())
    games = defaultdict(int)
    first = defaultdict(lambda: Counter())     # 执黑第一手
    rows = []

    for gid in sorted(meta):
        raw = mv.get(gid)
        if not raw:
            continue
        seq = coords(raw)
        if len(seq) < 20:
            continue
        g = meta[gid]
        b, w = g.get("black"), g.get("white")
        if not b or not w:
            continue
        per = {b: Counter(), w: Counter()}
        for i, (col, p) in enumerate(seq[:FIRST_N]):
            nm = b if col == 1 else w
            corner, kind = corner_type(p)
            if kind:
                per[nm][kind] += 1
        bf = seq[0]
        if bf[0] == 1:
            _, kind = corner_type(bf[1])
            first[b][kind or "other"] += 1

        row = {"id": gid, "date": g.get("date") or "", "b": dict(per[b]), "w": dict(per[w])}
        rows.append(row)
        for nm, c in per.items():
            if sum(c.values()) >= 1:
                acc[nm].update(c)
                games[nm] += 1

    out = {}
    for nm, c in acc.items():
        tot = sum(c.get(k, 0) for k in ("star", "komoku", "sansan",
                                       "mokuhazushi", "takamoku", "other"))
        if tot < MIN_CORNER or games[nm] < MIN_GAMES:
            continue
        fc = first[nm]
        ftot = sum(fc.values())
        out[nm] = {
            "games": games[nm],
            "corner": tot,
            **{k: round(c.get(k, 0) / tot, 4) for k in KINDS},
            "first_n": ftot,
            "first": {k: round(v / ftot, 4) for k, v in fc.most_common(4)} if ftot else {},
        }
    json.dump(out, open(os.path.join(WORK, "layout_axes.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open(os.path.join(WORK, "e16_layout_games.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print("棋手", len(out), "对局", len(rows))
    show = ("Takemiya Masaki", "Cho Chikun", "Kato Masao", "Otake Hideo",
            "Kobayashi Koichi", "Rin Kaiho", "Lee Changho", "Lee Sedol",
            "Gu Li", "Ke Jie", "Shin Jinseo", "Park Junghwan")
    print(f"{'棋手':16s} {'星':>6s} {'小目':>6s} {'三三':>6s} {'目外':>6s} {'高目':>6s}  执黑第一手")
    for nm in show:
        d = out.get(nm)
        if not d:
            print(f"{nm:16s}  —")
            continue
        fi = max(d["first"].items(), key=lambda kv: kv[1]) if d["first"] else ("-", 0)
        print(f"{nm:16s} {d['star']:.3f} {d['komoku']:.3f} {d['sansan']:.3f} "
              f"{d['mokuhazushi']:.3f} {d['takamoku']:.3f}  {fi[0]} {fi[1]:.0%}")


if __name__ == "__main__":
    main()
