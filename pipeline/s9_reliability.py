#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""s9_reliability.py — 分半信度：这些"棋风特征"是不是稳定量，还是噪声？

把每位棋手的对局按 gid 排序后奇偶分半，各自算 hit1，再看两半之间的相关。
相关高 = 该特征在棋手身上是稳定特质，可以展示；相关低 = 只是样本噪声，不能当"风格"卖。

    python pipeline/s9_reliability.py --annot _work/annot_M_v1.jsonl --min-games 30
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sgfutil import split_mv, sgf_xy


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return 0.0
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / (sxx ** 0.5 * syy ** 0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--annot", default="_work/annot_M_v1.jsonl")
    ap.add_argument("--names", default="_work/games_norm.jsonl")
    ap.add_argument("--parsed", default="_work/parsed.jsonl")
    ap.add_argument("--min-games", type=int, default=30)
    ap.add_argument("--out", default="_work/reliability.json")
    args = ap.parse_args()

    names = {}
    with open(args.names, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            names[g["id"]] = (g.get("black") or "?", g.get("white") or "?")

    # player -> gid -> [n_pos, hit1, rank_sum]
    per = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    with open(args.annot, encoding="utf-8") as f:
        for ln in f:
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            gid = r.get("g")
            nm = names.get(gid)
            if not nm:
                continue
            p = nm[0] if int(r.get("t") or 0) % 2 == 0 else nm[1]
            cell = per[p][gid]
            cell[0] += 1
            rk = r.get("rk")
            if rk:
                cell[1] += 1 if rk == 1 else 0
                cell[2] += int(rk)

    xs1, xs2, ys1, ys2 = [], [], [], []
    used = []
    for p, games in per.items():
        gids = sorted(games)
        if len(gids) < args.min_games:
            continue
        a = [0, 0, 0]
        b = [0, 0, 0]
        for i, gid in enumerate(gids):
            t = a if i % 2 == 0 else b
            c = games[gid]
            t[0] += c[0]
            t[1] += c[1]
            t[2] += c[2]
        if a[0] < 20 or b[0] < 20:
            continue
        xs1.append(a[1] / a[0])
        xs2.append(b[1] / b[0])
        ys1.append(a[2] / a[0])
        ys2.append(b[2] / b[0])
        used.append(p)

    r_hit = pearson(xs1, xs2)
    r_rank = pearson(ys1, ys2)

    # ---- 开局偏好（来自原始棋谱前 40 手）的分半信度 ----
    STAR = {3, 9, 15}
    op = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))  # player->gid->[plies,line4,star2]
    with open(args.parsed, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if str(g.get("sz") or "").strip() not in ("19", ""):
                continue
            mv = g.get("mv") or ""
            nm = names.get(g["id"])
            if not nm or not mv:
                continue
            pb, pw = nm
            seq = split_mv(mv)
            n = min(40, len(seq))
            for i in range(n):
                c, v = seq[i]
                p_ = sgf_xy(v)
                if p_ is None:
                    continue
                x, y = p_
                cell = op[pb if c == "B" else pw][g["id"]]
                L = min(x, 18 - x, y, 18 - y) + 1
                cell[0] += 1
                if L == 4:
                    cell[1] += 1
                if i < 2 and x in STAR and y in STAR:
                    cell[2] += 1

    ax, bx, ay, by, used2 = [], [], [], [], []
    for p, games in op.items():
        gids = sorted(games)
        if len(gids) < args.min_games:
            continue
        a, b = [0, 0, 0], [0, 0, 0]
        for i, gid in enumerate(gids):
            t = a if i % 2 == 0 else b
            c = games[gid]
            for k in range(3):
                t[k] += c[k]
        if a[0] < 100 or b[0] < 100:
            continue
        ax.append(a[1] / a[0]); bx.append(b[1] / b[0])
        ay.append(a[2] / 2.0); by.append(b[2] / 2.0)
        used2.append(p)
    r_l4 = pearson(ax, bx)
    r_star = pearson(ay, by)
    sb = lambda r: 2 * r / (1 + r) if r > -1 else 0.0
    out = dict(
        players=len(used),
        half_split_games=args.min_games,
        pearson_hit1=round(r_hit, 4),
        spearman_brown_hit1=round(sb(r_hit), 4),
        pearson_mean_rank=round(r_rank, 4),
        spearman_brown_mean_rank=round(sb(r_rank), 4),
        pearson_line4=round(r_l4, 4),
        spearman_brown_line4=round(sb(r_l4), 4),
        pearson_star_first=round(r_star, 4),
        spearman_brown_star_first=round(sb(r_star), 4),
        players_opening=len(used2),
        note="分半相关低说明该指标在棋手层面主要是噪声，不能当作稳定棋风对外呈现。",
    )
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
