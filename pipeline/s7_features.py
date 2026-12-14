#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""s7_features.py — 聚合每位棋手的风格特征向量。

三路输入，两遍扫描，内存占用只与棋手/对局元数据有关：
  _work/games_norm.jsonl  对局 id → 黑白双方姓名
  _work/parsed.jsonl      原始主分叉着法（布局偏好用前 40 手）
  _work/annot_M_v1.jsonl  M 层标注（pr/rk/ent/top，全部是"相对 AI 策略先验"的量）

输出 _work/style_feats.json

特征口径：
  hit1/hit3/hit5   实际着手落在 AI 第 1/3/5 选之内的比例
  mean_rank        实际着手在 361 点策略分布里的平均名次（1 = 首选）
  mean_p           实际着手被 AI 赋予的平均概率
  mean_entropy     该局面策略熵（nats），越小说明该棋手越处在"AI 也同意"的简单局面
  line3/4/5        前 40 手里落在三/四/五线的比例
  corner_*         第一手所在角
  star_first       第一手是否占星位
"""
import argparse
import json
import math
import os
import sys
import zlib
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sgfutil import split_mv, sgf_xy

N = 19
COLS = "ABCDEFGHJKLMNOPQRST"
STAR = {3, 9, 15}


def gtp(x, y):
    return COLS[x] + str(N - y)


def line_of(x, y):
    return min(x, N - 1 - x, y, N - 1 - y) + 1


def corner_of(x, y):
    return ("左" if x < 9 else "右") + ("上" if y < 9 else "下")


def load_names(path):
    m = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            m[g["id"]] = (g.get("black") or "?", g.get("white") or "?")
    return m


def opening_pass(path, names, feats, early_plies=40, board=19, hold=None):
    """前 40 手的线位/角部偏好。"""
    with open(path, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if str(g.get("sz") or "").strip() not in ("19", ""):
                continue
            mv = g.get("mv") or ""
            if hold and hold(g["id"]):
                continue
            nm = names.get(g["id"])
            if not nm or not mv:
                continue
            pb, pw = nm
            seq = split_mv(mv)
            n = min(early_plies, len(seq))
            for i in range(n):
                c, v = seq[i]
                p_ = sgf_xy(v)
                if p_ is None:
                    continue
                x, y = p_
                p = pb if c == "B" else pw
                a = feats[p]
                L = line_of(x, y)
                a["early"] += 1
                if L == 3:
                    a["line3"] += 1
                elif L == 4:
                    a["line4"] += 1
                elif L == 5:
                    a["line5"] += 1
                else:
                    a["line_other"] += 1
                if i < 2:
                    a["first_cnt"] += 1
                    a["corner"][corner_of(x, y)] += 1
                    if x in STAR and y in STAR:
                        a["star_first"] += 1
                if i < 60:
                    a["pt"][x * N + y] += 1
                    a["pt_tot"] += 1


def annot_pass(path, names, feats, hold=None):
    """M 层标注：pr(实际手概率) / rk(名次) / ent(熵)。"""
    np_, ng = 0, 0
    seen_gid = set()
    with open(path, encoding="utf-8") as f:
        for ln in f:
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            gid = r.get("g")
            if hold and hold(gid):
                continue
            nm = names.get(gid)
            if not nm:
                continue
            # s6 的 id 第二段是"此前已落子数"（0 基手序），偶数为黑
            ply = int(r.get("t") or 0)
            p = nm[0] if ply % 2 == 0 else nm[1]
            a = feats[p]
            if gid not in seen_gid:
                seen_gid.add(gid)
                a["n_games"] += 1
                ng += 1
            a["n_pos"] += 1
            np_ += 1
            a["pr_sum"] += float(r.get("pr") or 0.0)
            rk = r.get("rk")
            if rk:
                a["rank_sum"] += int(rk)
                if rk == 1:
                    a["hit1"] += 1
                if rk <= 3:
                    a["hit3"] += 1
                if rk <= 5:
                    a["hit5"] += 1
            a["ent_sum"] += float(r.get("ent") or 0.0)
    return ng, np_


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", default="_work/games_norm.jsonl")
    ap.add_argument("--parsed", default="_work/parsed.jsonl")
    ap.add_argument("--annot", default="_work/annot_M_v1.jsonl")
    ap.add_argument("--out", default="_work/style_feats.json")
    ap.add_argument("--min-pos", type=int, default=48)
    ap.add_argument("--holdout-mod", type=int, default=0,
                    help=">0 时把 crc32(id)%%mod==0 的对局整局留出，供 s8 评估，不进入特征")
    args = ap.parse_args()

    feats = defaultdict(lambda: {
        "n_pos": 0, "n_games": 0, "hit1": 0, "hit3": 0, "hit5": 0,
        "rank_sum": 0, "pr_sum": 0.0, "ent_sum": 0.0,
        "early": 0, "line3": 0, "line4": 0, "line5": 0, "line_other": 0,
        "corner": defaultdict(int), "star_first": 0, "first_cnt": 0,
        "pt": defaultdict(int), "pt_tot": 0,
    })

    mod = args.holdout_mod

    def held(gid):
        return mod > 0 and (zlib.crc32(str(gid).encode()) % mod) == 0

    names = load_names(args.names)
    opening_pass(args.parsed, names, feats, hold=held)
    n_annot_games, n_annot_pos = annot_pass(args.annot, names, feats, hold=held)

    players = {}
    for name, a in feats.items():
        if a["n_pos"] < args.min_pos:
            continue
        n = a["n_pos"]
        e = max(1, a["early"])
        players[name] = {
            "n_games": a["n_games"],
            "n_pos": n,
            "hit1": round(a["hit1"] / n, 4),
            "hit3": round(a["hit3"] / n, 4),
            "hit5": round(a["hit5"] / n, 4),
            "mean_rank": round(a["rank_sum"] / n, 3),
            "mean_p": round(a["pr_sum"] / n, 5),
            "mean_entropy": round(a["ent_sum"] / n, 3),
            "line3": round(a["line3"] / e, 4),
            "line4": round(a["line4"] / e, 4),
            "line5": round(a["line5"] / e, 4),
            "corner": {k: round(v / max(1, a["first_cnt"]), 3)
                       for k, v in sorted(a["corner"].items())},
            "star_first": round(a["star_first"] / max(1, a["first_cnt"]), 4),
            "pt_tot": a["pt_tot"],
            "pt": {str(k): v for k, v in sorted(a["pt"].items())},
        }

    keys = ["hit1", "hit3", "hit5", "mean_rank", "mean_p", "mean_entropy",
            "line3", "line4", "line5", "star_first"]
    pop = {}
    for k in keys:
        vals = [p[k] for p in players.values()]
        mu = sum(vals) / len(vals) if vals else 0.0
        sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5 if vals else 0.0
        pop[k] = {"mean": round(mu, 5), "sd": round(sd, 5)}
    for p in players.values():
        p["z"] = {k: (round((p[k] - pop[k]["mean"]) / pop[k]["sd"], 3)
                      if pop[k]["sd"] > 1e-9 else 0.0) for k in keys}

    out = {
        "meta": {
            "annot": os.path.basename(args.annot),
            "annot_games": n_annot_games,
            "annot_pos": n_annot_pos,
            "n_players": len(players),
            "min_pos": args.min_pos,
            "note": "特征为相对 AI 策略先验的统计偏离；属统计风格模拟，不代表棋手本人意图。",
        },
        "population": pop,
        "players": players,
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(json.dumps(out["meta"], ensure_ascii=False))
    tot = sum(p["n_pos"] for p in players.values())
    print("positions accounted:", tot)
    for nm, p in sorted(players.items(), key=lambda kv: -kv[1]["n_pos"])[:5]:
        print("%-22s pos=%-6d hit1=%.3f rank=%.2f ent=%.2f L4=%.3f"
              % (nm, p["n_pos"], p["hit1"], p["mean_rank"], p["mean_entropy"], p["line4"]))


if __name__ == "__main__":
    main()
