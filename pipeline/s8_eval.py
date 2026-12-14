#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""s8_eval.py — 离线评估"风格重排"到底有没有用（对留出局）。

做法：把 crc32(id) % mod == 0 的整局留出，s7 用 --holdout-mod 训练特征时完全不看它们；
然后在这些留出局的标注记录上，对同一条 top-8 候选列表做两种排序并比较：

    base   直接按 AI 策略概率排序
    style  按 概率 × (线位比)^λ1 × (落点频率比)^λ2 重排

指标：首选命中率 / 前三命中率 / MRR。若 style 不显著优于 base，说明重排是装饰，
不能对外宣称"能预测棋风"，只能作为弱偏好提示。

    python pipeline/s8_eval.py --feats _work/style_feats_holdout.json --mod 10
"""
import argparse
import json
import zlib
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sgfutil import split_mv, to_gtp

COLS = "ABCDEFGHJKLMNOPQRST"


def line_of(x, y):
    return min(x, 18 - x, y, 18 - y) + 1


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feats", default="_work/style_feats_holdout.json")
    ap.add_argument("--annot", default="_work/annot_M_v1.jsonl")
    ap.add_argument("--names", default="_work/games_norm.jsonl")
    ap.add_argument("--mod", type=int, default=10)
    ap.add_argument("--lam-line", type=float, default=0.60)
    ap.add_argument("--lam-pt", type=float, default=0.30)
    ap.add_argument("--parsed", default="_work/parsed.jsonl")
    ap.add_argument("--out", default="_work/eval_style.json")
    args = ap.parse_args()

    doc = json.load(open(args.feats, encoding="utf-8"))
    P = doc.get("players") or {}
    pop = doc.get("population") or {}

    ppts, ptot = defaultdict(int), 0
    for v in P.values():
        for k, c in (v.get("pt") or {}).items():
            ppts[k] += c
            ptot += c
    ptot = max(1, ptot)

    names = {}
    with open(args.names, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            names[g["id"]] = (g.get("black") or "?", g.get("white") or "?")

    def held(gid):
        return (zlib.crc32(str(gid).encode()) % args.mod) == 0

    # 只保留留出局的着法序列，用来还原每条的"第几手"，从而单独看布局阶段
    seqs = {}
    with open(args.parsed, encoding="utf-8") as f:
        for ln in f:
            try:
                g = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if not held(g["id"]):
                continue
            seqs[g["id"]] = [to_gtp(v) for _, v in split_mv(g.get("mv") or "")]
    used_ply = defaultdict(set)

    def ply_of(gid, pv, turn):
        """s6 的 t 就是 0 基手序；直接用，顺带校验着法一致。"""
        sq = seqs.get(gid)
        if not sq:
            return None
        t = int(turn or 0)
        if 0 <= t < len(sq) and sq[t] == pv:
            return t
        return None

    stat = defaultdict(lambda: defaultdict(int))
    stat_early = defaultdict(lambda: defaultdict(int))
    per = defaultdict(lambda: {"n": 0, "b1": 0, "s1": 0})

    with open(args.annot, encoding="utf-8") as f:
        for ln in f:
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            gid = r.get("g")
            if not held(gid):
                continue
            nm = names.get(gid)
            if not nm:
                continue
            name = nm[0] if r.get("t") == 1 else nm[1]
            me = P.get(name)
            if not me:
                continue
            top = r.get("top") or []
            pv = r.get("pv")
            if len(top) < 2 or not pv:
                continue
            if not any(m == pv for m, _ in top):
                continue  # 实际手不在候选内，两种排序都无法评

            # base 排序
            base = sorted(top, key=lambda z: -z[1])
            b_rank = next(i + 1 for i, (m, _) in enumerate(base) if m == pv)

            # style 重排
            scored = []
            for m, p in top:
                x = COLS.index(m[0])
                y = 19 - int(m[1:])
                L = line_of(x, y)
                mine_l = me.get("line%d" % L) if L in (3, 4, 5) else None
                if mine_l is None:
                    r_line = 1.0
                else:
                    pl = (pop.get("line%d" % L) or {}).get("mean") or 0.0
                    r_line = clamp((mine_l + 0.006) / (pl + 0.006), 0.6, 1.7)
                cnt = (me.get("pt") or {}).get(str(x * 19 + y), 0)
                tot = max(1, me.get("pt_tot") or 1)
                r_pt = clamp(((cnt / tot) + 2e-4) / ((ppts.get(str(x * 19 + y), 0) / ptot) + 2e-4),
                             0.55, 1.8)
                w = p * (r_line ** args.lam_line) * (r_pt ** args.lam_pt)
                scored.append((m, w))
            scored.sort(key=lambda z: -z[1])
            s_rank = next(i + 1 for i, (m, _) in enumerate(scored) if m == pv)

            ply = ply_of(gid, pv, r.get("t"))
            for key, rk in (("base", b_rank), ("style", s_rank)):
                if ply is not None and ply < 40:
                    st2 = stat_early[key]
                    st2["n"] += 1
                    st2["hit1"] += 1 if rk == 1 else 0
                    st2["hit3"] += 1 if rk <= 3 else 0
                    st2["rr"] += 1.0 / rk
                st = stat[key]
                st["n"] += 1
                st["hit1"] += 1 if rk == 1 else 0
                st["hit3"] += 1 if rk <= 3 else 0
                st["rr"] += 1.0 / rk
            per[name]["n"] += 1
            per[name]["b1"] += 1 if b_rank == 1 else 0
            per[name]["s1"] += 1 if s_rank == 1 else 0

    out = {}
    for k, st in stat.items():
        n = max(1, st["n"])
        out[k] = dict(n=st["n"], hit1=round(st["hit1"] / n, 4),
                      hit3=round(st["hit3"] / n, 4), mrr=round(st["rr"] / n, 4))
    b, s = out.get("base", {}), out.get("style", {})
    out["delta"] = dict(
        hit1=round(s.get("hit1", 0) - b.get("hit1", 0), 4),
        hit3=round(s.get("hit3", 0) - b.get("hit3", 0), 4),
        mrr=round(s.get("mrr", 0) - b.get("mrr", 0), 4),
    )
    out["params"] = dict(mod=args.mod, lam_line=args.lam_line, lam_pt=args.lam_pt,
                         n_players=len(P), note="留出局未参与特征训练；top-8 内重排")
    for k, st in stat_early.items():
        n = max(1, st["n"])
        out["early_" + k] = dict(n=st["n"], hit1=round(st["hit1"] / n, 4),
                                 hit3=round(st["hit3"] / n, 4), mrr=round(st["rr"] / n, 4))
    eb, es = out.get("early_base", {}), out.get("early_style", {})
    out["delta_early"] = dict(
        hit1=round(es.get("hit1", 0) - eb.get("hit1", 0), 4),
        hit3=round(es.get("hit3", 0) - eb.get("hit3", 0), 4),
        mrr=round(es.get("mrr", 0) - eb.get("mrr", 0), 4),
    )
    out["per_player"] = {k: dict(n=v["n"], b1=round(v["b1"] / max(1, v["n"]), 4),
                                 s1=round(v["s1"] / max(1, v["n"]), 4))
                         for k, v in sorted(per.items(), key=lambda kv: -kv[1]["n"])[:40]}
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("n=%d  base hit1=%.3f hit3=%.3f mrr=%.3f" %
          (b.get("n", 0), b.get("hit1", 0), b.get("hit3", 0), b.get("mrr", 0)))
    print("        style hit1=%.3f hit3=%.3f mrr=%.3f" %
          (s.get("hit1", 0), s.get("hit3", 0), s.get("mrr", 0)))
    print("delta  hit1=%+.4f hit3=%+.4f mrr=%+.4f" %
          (out["delta"]["hit1"], out["delta"]["hit3"], out["delta"]["mrr"]))
    if eb:
        print("early(n=%d) base hit1=%.3f -> style %.3f (%+.4f) mrr %+.4f" % (
            eb.get("n", 0), eb.get("hit1", 0), es.get("hit1", 0),
            out["delta_early"]["hit1"], out["delta_early"]["mrr"]))


if __name__ == "__main__":
    main()
