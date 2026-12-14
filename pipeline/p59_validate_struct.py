#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E17 验证：点三三的年代跃迁 + 信度。

2000 年以前几乎没人第一手就点三三；AI 之后成了标配。
这一步要看三件事：信度、按年的曲线、与 E16「自己下三三」的区别。
产物 _work/e17_validate.json
"""
import csv
import json
import os
from collections import defaultdict

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
METRICS = ("sansan", "knight", "encl", "d1")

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

    def decade(y):
        if not y or not str(y).isdigit():
            return "?"
        y = int(y)
        return "<1990" if y < 1990 else "1990s" if y < 2000 else "2000s" if y < 2010 else "2010+"

    # 按「棋手 × 年代」分开统计：同一人的不同年代不混在一起，
    # 否则李昌镐的 2017 对局会污染他的 2000s 画像。
    per = defaultdict(lambda: defaultdict(list))
    by_year = defaultdict(lambda: [0, 0, 0])  # year -> [sansan, knight, corners]
    annual = []
    for line in open(os.path.join(WORK, "e17_struct_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        bl, wh = names.get(g["id"], (None, None))
        y = years.get(g["id"], "")
        dec = decade(y)
        for nm, d in ((bl, g.get("b")), (wh, g.get("w"))):
            if not nm or not d or (d.get("corners") or 0) < 2:
                continue
            n = d["corners"]
            for k in METRICS:
                per[nm][k].append((g["id"], (d.get(k) or 0) / n))
            if y.isdigit():
                by_year[int(y)][0] += d.get("sansan") or 0
                by_year[int(y)][1] += d.get("knight") or 0
                by_year[int(y)][2] += n

    for y in sorted(by_year):
        s, k, c = by_year[y]
        if c >= 300:
            annual.append({"year": y, "sansan": round(s / c, 4),
                           "knight": round(k / c, 4), "corners": c})

    def cohort(nm):
        """取这位棋手局数最多的那个年代，只用该年代的对局做画像。"""
        cnt = defaultdict(int)
        for gid, _ in per[nm].get("sansan", []):
            cnt[decade(years.get(gid, ""))] += 1
        cnt.pop("?", None)
        if not cnt:
            return None
        return max(cnt, key=cnt.get)

    def subset(nm, dec):
        out = {}
        for k in METRICS:
            out[k] = [(g, v) for g, v in per[nm].get(k, [])
                      if decade(years.get(g, "")) == dec]
        return out

    rel = {}
    for k in METRICS:
        xs, ys = [], []
        for nm in per:
            dec = cohort(nm)
            if not dec:
                continue
            v = sorted(subset(nm, dec).get(k, []))
            if len(v) < 20:
                continue
            a = [x for i, (_, x) in enumerate(v) if i % 2 == 0]
            b = [x for i, (_, x) in enumerate(v) if i % 2 == 1]
            xs.append(sum(a) / len(a))
            ys.append(sum(b) / len(b))
        r = pearson(xs, ys)
        rel[k] = {"n": len(xs), "r": round(r, 3) if r else None,
                  "sb": round(2 * r / (1 + r), 3) if r else None}

    coh = defaultdict(lambda: defaultdict(list))
    for nm in per:
        dec = cohort(nm)
        if not dec:
            continue
        sub = subset(nm, dec)
        if len(sub["sansan"]) < 10:
            continue
        for k in METRICS:
            v = sub[k]
            if v:
                coh[dec][k].append(sum(x for _, x in v) / len(v))
    stats = {}
    for c, d in coh.items():
        for k, vs in d.items():
            if len(vs) < 5:
                continue
            m = sum(vs) / len(vs)
            sd = (sum((x - m) ** 2 for x in vs) / len(vs)) ** 0.5
            stats[(c, k)] = (m, sd, len(vs))

    z = {}
    for nm in per:
        dec = cohort(nm)
        if not dec:
            continue
        d = subset(nm, dec)
        if len(d["sansan"]) < 10:
            continue
        c = dec
        row = {"cohort": c, "g": len(d["sansan"])}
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
        zz = z.get(ro) if ro else None
        check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": bool(zz),
                      **({k: zz.get(k) for k in ("sansan", "knight", "encl",
                                                 "z_sansan", "z_knight", "z_encl", "cohort")}
                         if zz else {})})

    out = {"reliability": rel, "annual": annual,
           "cohort_stats": {f"{c}|{k}": [round(m, 4), round(sd, 4), n]
                            for (c, k), (m, sd, n) in stats.items()},
           "players": z, "labels": check}
    json.dump(out, open(os.path.join(WORK, "e17_validate.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("分半信度")
    for k in METRICS:
        print(f"  {k:8s} r={rel[k]['r']}  SB={rel[k]['sb']}  n={rel[k]['n']}")
    print("\n点三三率按年（角数≥300）")
    for a in annual:
        if a["year"] % 2 == 0 or a["year"] >= 2014:
            print(f"  {a['year']}  {a['sansan']*100:5.1f}%  ({a['corners']} 角)")
    print("\n标签对照")
    for c in check:
        if c["found"]:
            print(f"  {c['cn']:6s} {c['tag']:4s} 点三三 z={c['z_sansan']:+.2f} "
                  f"小飞挂 z={c['z_knight']:+.2f} 守角 z={c['z_encl']:+.2f}")


if __name__ == "__main__":
    main()
