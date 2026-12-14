#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E15 验证：攻击结局分布的四个比例，哪个信得过、窗口该取多长。

对 W=16 / W=30 各算一次分半信度，同一批对局，只差窗口长度。
再给年代内 z 与标签对照。
产物 _work/e15_validate.json
"""
import csv
import json
import os
from collections import defaultdict

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
METRICS = ("p_dead", "p_counter", "p_esc", "net")
WINDOWS = (16, 30)

cn2ro = {}
with open(os.path.join(WORK, "..", "棋手库_v1.csv"), encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        cn2ro[r["name_cn"]] = r["name_ro"]


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / (sxx * syy) ** 0.5


def main():
    names = {}
    years = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        names[g["id"]] = (g.get("black"), g.get("white"))
        years[g["id"]] = (g.get("date") or "")[:4]

    per = {W: defaultdict(lambda: defaultdict(list)) for W in WINDOWS}
    for line in open(os.path.join(WORK, "attack_outcome_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        bl, wh = names.get(g["id"], (None, None))
        for nm, d in ((bl, g.get("b")), (wh, g.get("w"))):
            if not nm or not d:
                continue
            for W in WINDOWS:
                dd = d.get(str(W))
                if not dd or (dd.get("atk") or 0) < 3:
                    continue
                n = dd["atk"]
                per[W][nm]["p_dead"].append((g["id"], dd["dead"] / n))
                per[W][nm]["p_counter"].append((g["id"], dd["counter"] / n))
                per[W][nm]["p_esc"].append((g["id"], dd["esc"] / n))
                per[W][nm]["net"].append((g["id"], (dd["dead"] - dd["counter"]) / n))

    rel = {}
    for W in WINDOWS:
        rel[W] = {}
        for k in METRICS:
            xs, ys = [], []
            for nm, d in per[W].items():
                v = sorted(d.get(k, []))
                if len(v) < 12:
                    continue
                a = [x for i, (_, x) in enumerate(v) if i % 2 == 0]
                b = [x for i, (_, x) in enumerate(v) if i % 2 == 1]
                xs.append(sum(a) / len(a))
                ys.append(sum(b) / len(b))
            r = pearson(xs, ys)
            rel[W][k] = {"n": len(xs), "r": round(r, 3) if r else None,
                         "sb": round(2 * r / (1 + r), 3) if r else None}

    W = 30
    def cohort(nm):
        ys = [int(years[g]) for g, _ in per[W][nm].get("net", []) if years.get(g, "").isdigit()]
        if not ys:
            return "?"
        mid = sorted(ys)[len(ys) // 2]
        return "<1990" if mid < 1990 else "1990s" if mid < 2000 else "2000s" if mid < 2010 else "2010+"

    coh = defaultdict(lambda: defaultdict(list))
    for nm, d in per[W].items():
        if len(d.get("net", [])) < 8:
            continue
        c = cohort(nm)
        for k in METRICS:
            v = d.get(k, [])
            if v:
                coh[c][k].append(sum(x for _, x in v) / len(v))
    stats = {}
    for c, d in coh.items():
        for k, vs in d.items():
            if len(vs) < 5:
                continue
            m = sum(vs) / len(vs)
            sd = (sum((x - m) ** 2 for x in vs) / len(vs)) ** 0.5
            stats[(c, k)] = (m, sd, len(vs))

    z = {}
    for nm, d in per[W].items():
        if len(d.get("net", [])) < 8:
            continue
        c = cohort(nm)
        row = {"cohort": c, "g": len(d["net"])}
        for k in METRICS:
            v = d.get(k, [])
            if not v:
                continue
            val = sum(x for _, x in v) / len(v)
            m, sd, _ = stats.get((c, k), (None, None, 0))
            row[k] = round(val, 4)
            row["z_" + k] = round((val - m) / sd, 2) if sd else None
        z[nm] = row

    lab = json.load(open(os.path.join(WORK, "e11_validate.json"), encoding="utf-8"))
    check = []
    for cn, t in lab.items():
        ro = cn2ro.get(cn)
        if not ro or ro not in z:
            check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": False})
            continue
        check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": True,
                      **{k: z[ro].get(k) for k in ("p_dead", "p_counter", "p_esc", "net",
                                                   "z_p_dead", "z_p_counter", "z_p_esc", "z_net")}})

    out = {"reliability": {str(W): rel[W] for W in WINDOWS},
           "cohort_stats": {f"{c}|{k}": [round(m, 4), round(sd, 4), n]
                            for (c, k), (m, sd, n) in stats.items()},
           "players": z, "labels": check}
    json.dump(out, open(os.path.join(WORK, "e15_validate.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("分半信度（同一批对局，只换窗口）")
    print(f"  {'指标':10s} {'W=16 r':>8s} {'W=16 SB':>8s} {'W=30 r':>8s} {'W=30 SB':>8s}")
    for k in METRICS:
        a, b = rel[16][k], rel[30][k]
        print(f"  {k:10s} {a['r']:>8} {a['sb']:>8} {b['r']:>8} {b['sb']:>8}")
    print("\n标签对照（W=30）")
    for c in check:
        if c["found"]:
            print(f"  {c['cn']:6s} {c['tag']:4s} dead z={c['z_p_dead']:+.2f} "
                  f"esc z={c['z_p_esc']:+.2f} cnt z={c['z_p_counter']:+.2f} "
                  f"net z={c['z_net']:+.2f}")


if __name__ == "__main__":
    main()
