#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E17：布局结构 —— 守住自己的角，还是先去挂别人的角。

E16 量的是「你把子放在角上哪个点」，这一步量**接下来做什么**：
占完角之后，是先在自己角上补一手（守角），还是先把对方角挂住/点掉。

定义（只看前 24 手，四个角各自独立）：
  占角   第一个落在该角的人确立 owner
  守角   owner 在该角上走一手，距自己已有子 ≤2 路，且**对方还没挂过来**
  挂角   对方第一次在该角走子，距 owner 的子 ≤3 路
挂角再按到 owner 子的切比雪夫距离分：1 路（贴身）、(1,2) 小飞、其他。

产物 _work/layout_struct.json、_work/e17_struct_games.jsonl
"""
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
from p46_thick import coords, N  # noqa: E402

FIRST_N = 24
MIN_CORNER = 100
MIN_GAMES = 10
CORNERS = ((0, 0), (N - 1, 0), (0, N - 1), (N - 1, N - 1))


def corner_of(p):
    x, y = p % N, p // N
    best, bd = None, 99
    for i, (cx, cy) in enumerate(CORNERS):
        dx, dy = abs(x - cx), abs(y - cy)
        if dx < 6 and dy < 6 and dx + dy < bd:
            best, bd = i, dx + dy
    return best


def cheb(a, b):
    return max(abs(a % N - b % N), abs(a // N - b // N))


def scan(seq):
    """返回 (corners, encl, appr, appr_kind)，都是本次对局该方的计数。"""
    st = {}
    for col, p in seq[:FIRST_N]:
        c = corner_of(p)
        if c is None:
            continue
        s = st.setdefault(c, {"owner": col, "stones": [], "appr": 0, "encl": 0, "kind": None})
        if s["owner"] == col:
            if s["stones"] and s["appr"] == 0:
                if any(cheb(p, q) <= 2 for q in s["stones"]):
                    s["encl"] += 1
            s["stones"].append(p)
        else:
            if s["appr"] == 0 and s["stones"]:
                d = min(cheb(p, q) for q in s["stones"])
                if d <= 3:
                    s["appr"] = 1
                    cx, cy = CORNERS[c]
                    dx, dy = abs(p % N - cx), abs(p // N - cy)
                    if {dx, dy} == {2}:
                        s["kind"] = "sansan"          # 点三三：落在 3-3 点
                    elif d == 1:
                        s["kind"] = "d1"              # 贴身（非三三）
                    elif d == 2:
                        s["kind"] = "knight"          # 小飞挂
                    else:
                        s["kind"] = "far"
    out = {"corners": 0, "encl": 0, "appr": 0, "d1": 0, "knight": 0, "far": 0,
           "sansan": 0}
    for s in st.values():
        out["corners"] += 1
        out["encl"] += s["encl"]
        out["appr"] += s["appr"]
        if s["kind"]:
            out[s["kind"]] += 1
    return out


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

    acc = defaultdict(Counter)
    games = defaultdict(int)
    rows = []
    for gid in sorted(meta):
        raw = mv.get(gid)
        if not raw:
            continue
        seq = coords(raw)
        if len(seq) < 40:
            continue
        g = meta[gid]
        b, w = g.get("black"), g.get("white")
        if not b or not w:
            continue
        per_b = scan(seq)
        per_w = scan([(3 - c, p) for c, p in seq])   # 换边看白方的结构
        row = {"id": gid, "date": g.get("date") or "", "b": per_b, "w": per_w}
        rows.append(row)
        for nm, d in ((b, per_b), (w, per_w)):
            if d["corners"] >= 2:
                acc[nm].update(d)
                games[nm] += 1

    out = {}
    for nm, c in acc.items():
        if c["corners"] < MIN_CORNER or games[nm] < MIN_GAMES:
            continue
        n = c["corners"]
        out[nm] = {
            "games": games[nm], "corners": n,
            "encl": round(c["encl"] / n, 4),
            "appr": round(c["appr"] / n, 4),
            "d1": round(c["d1"] / n, 4),
            "knight": round(c["knight"] / n, 4),
            "sansan": round(c["sansan"] / n, 4),
            "far": round(c["far"] / n, 4),
        }
    json.dump(out, open(os.path.join(WORK, "layout_struct.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open(os.path.join(WORK, "e17_struct_games.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print("棋手", len(out), "对局", len(rows))
    print(f"{'棋手':16s} {'守角':>6s} {'点三三':>6s} {'小飞挂':>6s} {'贴身':>6s}  角数")
    for nm in ("Otake Hideo", "Kato Masao", "Rin Kaiho", "Takemiya Masaki",
               "Cho Chikun", "Kobayashi Koichi", "Lee Changho", "Lee Sedol",
               "Gu Li", "Ke Jie", "Shin Jinseo", "Park Junghwan"):
        d = out.get(nm)
        print(f"{nm:16s} {d['encl']:.3f} {d['sansan']:.3f} {d['knight']:.3f} "
              f"{d['d1']:.3f}  {d['corners']}" if d else f"{nm:16s}  —")


if __name__ == "__main__":
    main()
