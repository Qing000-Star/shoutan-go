#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E14 验证：攻击收益（kill / cap / follow）站不站得住。

1) 分半信度（按局奇偶分半，Spearman-Brown）
2) 年代分层 z
3) 与 E13 的「紧气攻率」和 E11 的落点轴比相关 —— 确认不是换皮
4) 标签对照（厚势 / 战斗 / 攻击型）
产物 _work/e14_validate.json
"""
import csv
import json
import os
from collections import defaultdict

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
METRICS = ("kill", "cap", "capn", "esc", "follow", "atk_rate")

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


def value(d):
    """单局指标。"""
    atk = d.get("atk") or 0
    if atk < 3:
        return {}
    return {"kill": d["kill"] / atk, "cap": d["caps"] / atk,
            "capn": d.get("capn", 0) / atk, "esc": d.get("esc", 0) / atk,
            "follow": d["follow"] / atk, "atk_rate": atk / max(1, d["plies"])}


def main():
    names = {}
    years = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        names[g["id"]] = (g.get("black"), g.get("white"))
        years[g["id"]] = (g.get("date") or "")[:4]

    per = defaultdict(lambda: defaultdict(list))     # player -> metric -> [(gid, v)]
    for line in open(os.path.join(WORK, "attack_games.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        bl, wh = names.get(g["id"], (None, None))
        for nm, d in ((bl, g.get("b")), (wh, g.get("w"))):
            if not nm or not d:
                continue
            for k, v in value(d).items():
                per[nm][k].append((g["id"], v))

    # 1) 分半信度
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

    # 2) 年代分层 z
    def cohort(nm):
        ys = [int(years[g]) for g, _ in per[nm].get("cap", []) if years.get(g, "").isdigit()]
        if not ys:
            return "?"
        mid = sorted(ys)[len(ys) // 2]
        return "<1990" if mid < 1990 else "1990s" if mid < 2000 else "2000s" if mid < 2010 else "2010+"

    coh = defaultdict(lambda: defaultdict(list))
    for nm, d in per.items():
        if len(d.get("cap", [])) < 8:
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
        if len(d.get("cap", [])) < 8:
            continue
        c = cohort(nm)
        row = {"cohort": c, "g": len(d.get("cap", []))}
        for k in METRICS:
            v = d.get(k, [])
            if not v:
                continue
            val = sum(x for _, x in v) / len(v)
            m, sd, _ = stats.get((c, k), (None, None, 0))
            row[k] = round(val, 4)
            row["z_" + k] = round((val - m) / sd, 2) if sd else None
        z[nm] = row

    # 3) 与 E13 / E11 的相关
    thick = json.load(open(os.path.join(WORK, "thick_axes.json"), encoding="utf-8"))
    axes = json.load(open(os.path.join(WORK, "style_axes.json"), encoding="utf-8"))
    corr = {}
    for k in ("cap", "capn", "esc", "follow"):
        xs, ys, zs, ts = [], [], [], []
        for nm, d in per.items():
            if nm in axes and nm in thick and d.get(k):
                xs.append(sum(x for _, x in d[k]) / len(d[k]))
                ys.append(thick[nm]["attack"])
                zs.append(axes[nm]["line4"])
                ts.append(axes[nm]["center"])
        corr[k] = {"e13_attack": round(pearson(xs, ys), 3),
                   "line4": round(pearson(xs, zs), 3),
                   "center": round(pearson(xs, ts), 3), "n": len(xs)}

    # 4) 标签
    lab = json.load(open(os.path.join(WORK, "e11_validate.json"), encoding="utf-8"))
    check = []
    for cn, t in lab.items():
        ro = cn2ro.get(cn)
        if not ro or ro not in z:
            check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": False})
            continue
        check.append({"cn": cn, "tag": t.get("tag"), "ro": ro, "found": True,
                      **{k: z[ro].get(k) for k in ("kill", "cap", "capn", "esc",
                                                   "z_kill", "z_cap", "z_capn", "z_esc")}})

    out = {"reliability": rel,
           "cohort_stats": {f"{c}|{k}": [round(m, 4), round(sd, 4), n]
                            for (c, k), (m, sd, n) in stats.items()},
           "players": z, "labels": check, "corr": corr}
    json.dump(out, open(os.path.join(WORK, "e14_validate.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("分半信度")
    for k, v in rel.items():
        print(f"  {k:8s} r={v['r']}  SB={v['sb']}  n={v['n']}")
    print("\n与既有轴的相关")
    for k, v in corr.items():
        print(f"  {k:5s} E13.attack r={v['e13_attack']}  line4 r={v['line4']}  "
              f"center r={v['center']}  n={v['n']}")
    print("\n标签对照")
    for c in check:
        if c["found"]:
            print(f"  {c['cn']:6s} {c['tag']:4s} cap z={c['z_cap']:+.2f} "
                  f"capn z={c['z_capn']:+.2f} esc z={c['z_esc']:+.2f} "
                  f"kill z={c['z_kill']:+.2f}")


if __name__ == "__main__":
    main()
