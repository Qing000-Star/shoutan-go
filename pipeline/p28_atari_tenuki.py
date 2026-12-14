#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「被叫吃时的选择」——一个真正会因人而异的棋风指标

E7 的意外发现：面对"刚被叫吃"，六位顶尖棋手的应对**高度一致**
（三线占比从 0.22 掉到 0.15，邻接率从 0.73 升到 0.92），身份度反而略降。
也就是说，压力不放大个性，反而抹平个性。

但抹平的是"下在哪里"，不是"救不救"。于是换个问法：
  被对手叫吃之后，这一手是就地应对，还是转身去下别处（弃子/转换）？
这个比例在棋手之间是否有差异、是否可复现？如果是，它就是一个
比"三线占比"更干净的个人特征——而且能落成一句人话。
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(WORK, "e8_atari_tenuki.json")

import p27_pressure as pp
import sgfutil

FLAT = os.path.join(HERE, "..", "棋手库_v1.csv")


def roster():
    import csv
    names = {}
    with open(FLAT, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            names[r["name_ro"]] = r["name_cn"]
    return names


def main():
    t0 = time.time()
    names = roster()
    want = set(names)
    stat = {}          # player -> dict(n_move, n_press, n_tenuki, games)
    games = []
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        d = json.loads(line)
        if d.get("year") is None or d["year"] < 2010:
            continue
        if d.get("komi") is None:
            continue
        if d["black"] not in want and d["white"] not in want:
            continue
        games.append((d["id"], d["black"], d["white"]))
    print("games", len(games), flush=True)

    MV = pp.load_mv([g[0] for g in games])
    per_game = {}
    for i, (gid, bl, wh) in enumerate(games):
        mv = sgfutil.split_mv(MV.get(gid, ""))
        if not mv or len(mv) < 60:
            continue
        try:
            fl = pp.replay_flags(mv)
        except Exception:
            continue
        rows = []
        for f in fl:
            who = bl if f["color"] == "B" else wh
            s = stat.setdefault(who, dict(n_move=0, n_press=0, n_tenuki=0))
            s["n_move"] += 1
            if f["new_atari"]:
                s["n_press"] += 1
                if f["follow"] == 0:
                    s["n_tenuki"] += 1
            rows.append((who, f["new_atari"], f["follow"]))
        per_game[gid] = rows
        if (i + 1) % 3000 == 0:
            print("  %d/%d  %ds" % (i + 1, len(games), int(time.time() - t0)), flush=True)

    out = []
    for name, s in stat.items():
        if s["n_press"] >= 60:
            out.append(dict(name=name, name_cn=names.get(name, name),
                            n_move=s["n_move"], n_press=s["n_press"],
                            tenuki=round(s["n_tenuki"] / s["n_press"], 4)))
    out.sort(key=lambda x: -x["tenuki"])
    print("players with >=60 pressure spots: %d" % len(out), flush=True)
    for x in out[:8]:
        print("  %-16s %-4s n=%5d tenuki=%.3f" % (x["name"], x["name_cn"], x["n_press"], x["tenuki"]), flush=True)
    print("  ...")
    for x in out[-5:]:
        print("  %-16s %-4s n=%5d tenuki=%.3f" % (x["name"], x["name_cn"], x["n_press"], x["tenuki"]), flush=True)

    # 分半复现：按局随机对半，各自重算，看两个人的排名是否一致
    gids = [g for g in per_game if per_game[g]]
    rng = np.random.default_rng(7)
    rng.shuffle(gids)
    half = set(gids[: len(gids) // 2])
    a, b = {}, {}
    for gid, rows in per_game.items():
        tgt = a if gid in half else b
        for who, na, fol in rows:
            d = tgt.setdefault(who, [0, 0])
            if na:
                d[0] += 1
                if fol == 0:
                    d[1] += 1
    print("split-half by minimum pressure spots per half:", flush=True)
    table = {}
    for th in (30, 100, 300, 800):
        common = [n for n in a if n in b and a[n][0] >= th and b[n][0] >= th]
        if len(common) < 6:
            continue
        x = np.array([a[n][1] / a[n][0] for n in common])
        y = np.array([b[n][1] / b[n][0] for n in common])
        r = float(np.corrcoef(x, y)[0, 1])
        sb = 2 * r / (1 + r) if r > -1 else None
        table[str(th)] = dict(n=len(common), r=round(r, 3),
                              sb=round(sb, 3) if sb is not None else None)
        print("  >=%4d spots: n=%3d  r=%.3f  SB=%.3f" % (th, len(common), r, sb or 0), flush=True)
    r = table.get("30", {}).get("r")
    sb = table.get("30", {}).get("sb")

    json.dump(dict(players=out, split_half=table,
                   seconds=round(time.time() - t0, 1)),
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT, flush=True)


if __name__ == "__main__":
    main()
