#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E13 验证：厚味（薄棋率）与攻击（紧气攻）两条新轴站不站得住。

1) 分半信度：同一位棋手的对局按 id 排序奇偶分半，两半均值相关（Spearman-Brown）
2) 年代分层：同年代内 z，避免「古棋/今棋」整体差异
3) 与已知标签对照（E11 的 17 人手工标签）
4) 与既有轴（四线率、中腹率）的相关，确认它不是换皮
产物 _work/e13_validate.json
"""
import csv
import json
import os
from collections import defaultdict

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
METRICS = ("w1r", "solid", "attack", "atari", "press")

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
    per = defaultdict(lambda: defaultdict(list))   # player -> metric -> [(gid, v)]
    years = defaultdict(list)
    for line in open(os.path.join(WORK, "thick_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        y = g.get("date", "")[:4]
        for side in ("b", "w"):
            d = g.get(side)
            if not d:
                continue
            # thick_games 里没有名字，用 games_clean 的映射补
        # 名字在 games_clean 里有，这里按 id 反查
    # 重建 id -> (black, white)
    names = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        names[g["id"]] = (g.get("black"), g.get("white"), (g.get("date") or "")[:4])

    for line in open(os.path.join(WORK, "thick_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        bl, wh, yr = names.get(g["id"], (None, None, ""))
        for nm, d in ((bl, g.get("b")), (wh, g.get("w"))):
            if not nm or not d:
                continue
            for k in METRICS:
                if d.get(k) is not None:
                    per[nm][k].append((g["id"], d[k]))
            years[nm].append(yr)

    # 分半信度
    rel = {}
    for k in METRICS:
        xs, ys = [], []
        for nm, d in per.items():
            v = sorted(d.get(k, []))
            if len(v) < 12:
                continue
            a = [x for i, (_, x) in enumerate(v) if i % 2 == 0]
            b = [x for i, (_, x) in enumerate(v) if i % 2 == 1]
            xs.append(sum(a) / len(a))
            ys.append(sum(b) / len(b))
        r = pearson(xs, ys)
        rel[k] = {"n": len(xs), "r": round(r, 3) if r else None,
                  "sb": round(2 * r / (1 + r), 3) if r else None}

    # 年代分层 z（按中间年份分 1990 前 / 1990s / 2000s / 2010+）
    def cohort(nm):
        ys = [int(y) for y in years[nm] if y.isdigit()]
        if not ys:
            return "?"
        mids = sorted(ys)[len(ys) // 2]
        return "<1990" if mids < 1990 else "1990s" if mids < 2000 else "2000s" if mids < 2010 else "2010+"

    coh = defaultdict(lambda: defaultdict(list))
    for nm, d in per.items():
        c = cohort(nm)
        for k in METRICS:
            v = d.get(k, [])
            if len(v) >= 8:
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
        c = cohort(nm)
        z[nm] = {"cohort": c, "g": len(d.get("w1r", []))}
        for k in METRICS:
            v = d.get(k, [])
            if not v:
                continue
            val = sum(x for _, x in v) / len(v)
            m, sd, _ = stats.get((c, k), (None, None, 0))
            z[nm][k] = round(val, 4)
            z[nm]["z_" + k] = round((val - m) / sd, 2) if sd else None

    # 与 E11 标签对照
    lab = json.load(open(os.path.join(WORK, "e11_validate.json"), encoding="utf-8"))
    check = []
    for cn, t in lab.items():
        ro = cn2ro.get(cn)
        if not ro or ro not in z:
            check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": False})
            continue
        check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": True,
                      "z_w1r": z[ro].get("z_w1r"), "z_attack": z[ro].get("z_attack"),
                      "z_solid": z[ro].get("z_solid"), "z_atari": z[ro].get("z_atari")})

    # 与既有轴的相关
    axes = json.load(open(os.path.join(WORK, "style_axes.json"), encoding="utf-8"))
    corr = {}
    for k in ("w1r", "attack"):
        xs, ys, zs = [], [], []
        for nm in per:
            if nm in axes and per[nm].get(k):
                xs.append(sum(x for _, x in per[nm][k]) / len(per[nm][k]))
                ys.append(axes[nm]["line4"])
                zs.append(axes[nm]["center"])
        corr[k] = {"line4": round(pearson(xs, ys), 3), "center": round(pearson(xs, zs), 3), "n": len(xs)}

    out = {"reliability": rel, "cohort_stats": {f"{c}|{k}": [round(m, 4), round(sd, 4), n]
                                                for (c, k), (m, sd, n) in stats.items()},
           "players": z, "labels": check, "corr": corr}
    json.dump(out, open(os.path.join(WORK, "e13_validate.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("分半信度")
    for k, v in rel.items():
        print(f"  {k:8s} r={v['r']}  SB={v['sb']}  n={v['n']}")
    print("\n与既有轴的相关")
    for k, v in corr.items():
        print(f"  {k:8s} line4 r={v['line4']}  center r={v['center']}  n={v['n']}")
    print("\n标签对照（厚势/治孤/攻击）")
    for c in check:
        if c["found"]:
            print(f"  {c['cn']:6s} {c['tag']:6s} w1r z={c['z_w1r']:+.2f} attack z={c['z_attack']:+.2f} "
                  f"solid z={c['z_solid']:+.2f} atari z={c['z_atari']:+.2f}")
        else:
            print(f"  {c['cn']:6s} {c['tag']:6s} (无数据)")


if __name__ == "__main__":
    main()
