#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E16 验证：布局口味的信度与年代内 z。

角部着手是高频事件（每人上百次），预期信度远高于攻击类。
同时验证一个常识：昭和小目 vs 现代星位 / 三三回潮，能不能被数据直接看出来。
产物 _work/e16_validate.json
"""
import csv
import json
import os
from collections import defaultdict

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
METRICS = ("star", "komoku", "sansan")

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
    names, years = {}, {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        names[g["id"]] = (g.get("black"), g.get("white"))
        years[g["id"]] = (g.get("date") or "")[:4]

    per = defaultdict(lambda: defaultdict(list))
    for line in open(os.path.join(WORK, "e16_layout_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        bl, wh = names.get(g["id"], (None, None))
        for nm, d in ((bl, g.get("b")), (wh, g.get("w"))):
            if not nm or not d:
                continue
            tot = sum(d.get(k, 0) for k in ("star", "komoku", "sansan",
                                            "mokuhazushi", "takamoku", "other"))
            if tot < 3:
                continue
            for k in METRICS:
                per[nm][k].append((g["id"], d.get(k, 0) / tot))

    rel = {}
    for k in METRICS:
        xs, ys = [], []
        for nm, d in per.items():
            v = sorted(d.get(k, []))
            if len(v) < 20:
                continue
            a = [x for i, (_, x) in enumerate(v) if i % 2 == 0]
            b = [x for i, (_, x) in enumerate(v) if i % 2 == 1]
            xs.append(sum(a) / len(a))
            ys.append(sum(b) / len(b))
        r = pearson(xs, ys)
        rel[k] = {"n": len(xs), "r": round(r, 3) if r else None,
                  "sb": round(2 * r / (1 + r), 3) if r else None}

    def cohort(nm):
        ys = [int(years[g]) for g, _ in per[nm].get("star", []) if years.get(g, "").isdigit()]
        if not ys:
            return "?"
        mid = sorted(ys)[len(ys) // 2]
        return "<1990" if mid < 1990 else "1990s" if mid < 2000 else "2000s" if mid < 2010 else "2010+"

    coh = defaultdict(lambda: defaultdict(list))
    for nm, d in per.items():
        if len(d.get("star", [])) < 10:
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
    for nm, d in per.items():
        if len(d.get("star", [])) < 10:
            continue
        c = cohort(nm)
        row = {"cohort": c, "g": len(d["star"])}
        for k in METRICS:
            v = d.get(k, [])
            if not v:
                continue
            val = sum(x for _, x in v) / len(v)
            m, sd, _ = stats.get((c, k), (None, None, 0))
            row[k] = round(val, 4)
            row["z_" + k] = round((val - m) / sd, 2) if sd else None
        z[nm] = row

    # 与既有轴的相关（同期人群）
    corr = {}
    for fn, key in (("style_axes.json", "line4"), ("thick_axes.json", "thick_pct")):
        p = os.path.join(WORK, fn)
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        xs, ys = [], []
        for nm, r in z.items():
            o = d.get(nm)
            if not o or o.get(key) is None:
                continue
            xs.append(r["star"])
            ys.append(o[key])
        c = pearson(xs, ys)
        corr[key] = {"n": len(xs), "r": round(c, 3) if c else None}

    lab = json.load(open(os.path.join(WORK, "e11_validate.json"), encoding="utf-8"))
    check = []
    for cn, t in lab.items():
        ro = cn2ro.get(cn)
        zz = z.get(ro) if ro else None
        check.append({"cn": cn, "tag": t.get("tag"), "ro": ro,
                      "found": bool(zz),
                      **({k: zz.get(k) for k in ("star", "komoku", "sansan",
                                                 "z_star", "z_komoku", "z_sansan", "cohort")}
                         if zz else {})})

    out = {"reliability": rel,
           "cohort_stats": {f"{c}|{k}": [round(m, 4), round(sd, 4), n]
                            for (c, k), (m, sd, n) in stats.items()},
           "corr": corr, "players": z, "labels": check}
    json.dump(out, open(os.path.join(WORK, "e16_validate.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("分半信度")
    for k in METRICS:
        print(f"  {k:8s} r={rel[k]['r']}  SB={rel[k]['sb']}  n={rel[k]['n']}")
    print("与既有轴相关：", corr)
    print("\n年代均值（星 / 小目 / 三三）")
    for c in ("<1990", "1990s", "2000s", "2010+"):
        print(f"  {c:6s}", " ".join(
            f"{k}={stats[(c,k)][0]:.3f}(sd{stats[(c,k)][1]:.3f},{stats[(c,k)][2]}人)"
            if (c, k) in stats else f"{k}=—" for k in METRICS))
    print("\n标签对照")
    for c in check:
        if c["found"]:
            print(f"  {c['cn']:6s} {c['tag']:4s} 星 z={c['z_star']:+.2f} "
                  f"小目 z={c['z_komoku']:+.2f} 三三 z={c['z_sansan']:+.2f}")


if __name__ == "__main__":
    main()
