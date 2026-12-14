#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E11：网上评价 vs 数据实测。

两件事：
1. 拿人工判读的「公认标签」当外部标准，看哪几个数据轴真的对得上；
2. 所有轴按年代做 z 标准化——不标准化，跨代比较全是年代漂移。
"""
import csv
import json
import os
from statistics import mean, pstdev

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")

# 人工判读：依据 360 搜索摘要（原文见 _work/web_style.json），只放评价明确的人
LABELS = {
    "武宫正树": "厚势", "大竹英雄": "厚势", "山下敬吾": "厚势",
    "赵治勋": "实地", "小林光一": "实地",
    "加藤正夫": "战斗", "李世石": "战斗", "刘昌赫": "战斗", "古力": "战斗", "时越": "战斗",
    "马晓春": "轻灵", "柯洁": "轻灵", "曹薰铉": "轻灵",
    "李昌镐": "稳健", "申真谞": "稳健", "朴廷桓": "稳健", "林海峰": "稳健",
}
def cohort(y):
    """按年代分四档（1980 年前 / 1990 年代 / 2000 年代 / 2010 年后），每档样本都够。"""
    return 0 if y < 1995 else 1 if y < 2005 else 2 if y < 2015 else 3


FEATS = ["line3", "line4", "center", "contact_open", "spread", "resp1", "chain2", "tenuki"]


def load():
    ro = {}
    for r in csv.DictReader(open(os.path.join(HERE, "..", "棋手库_v1.csv"), encoding="utf-8-sig")):
        ro[r["name_cn"]] = r["name_ro"]
    axes = json.load(open(os.path.join(WORK, "style_axes.json"), encoding="utf-8"))
    fig = json.load(open(os.path.join(WORK, "style_fight.json"), encoding="utf-8"))
    for k, v in fig.items():
        if k in axes:
            axes[k].update({f: v[f] for f in ("resp1", "chain2", "chain3", "n")})
    ten_raw = json.load(open(os.path.join(WORK, "e9_tenuki_stable.json"), encoding="utf-8"))["players"]
    ten = {v["name"]: v["post"] * 100 for v in ten_raw}
    for k in list(axes):
        axes[k]["tenuki"] = ten.get(k)
    rows = {}
    for cn, tag in LABELS.items():
        k = ro.get(cn)
        if not k or k not in axes:
            print("  miss", cn); continue
        a = axes[k]
        rows[cn] = dict(tag=tag, mid=(a["y0"] + a["y1"]) / 2, games=a["games"],
                        line3=a["line3"], line4=a["line4"], center=a["center"],
                        contact_open=a["contact_open"], spread=a["spread"],
                        resp1=a.get("resp1"), chain2=a.get("chain2"),
                        tenuki=ten.get(k))
    return axes, rows


def zscores(axes, rows):
    """按十年段做组内 z（同代内比较才有意义）。"""
    buckets = {}
    for k, a in axes.items():
        d = cohort((a["y0"] + a["y1"]) / 2)
        buckets.setdefault(d, []).append(a)
    for f in FEATS:
        for d, arr in buckets.items():
            v = [x[f] for x in arr if x.get(f) is not None]
            if len(v) < 8:
                continue
            mu, sd = mean(v), pstdev(v) or 1
            for x in arr:
                if x.get(f) is not None:
                    x["z_" + f] = (x[f] - mu) / sd
    for cn, r in rows.items():
        # 找到它所属年代桶的统计量
        for f in FEATS:
            d = cohort(r["mid"])
            arr = buckets.get(d, [])
            v = [x[f] for x in arr if x.get(f) is not None]
            if len(v) >= 8 and r[f] is not None:
                r["z_" + f] = (r[f] - mean(v)) / (pstdev(v) or 1)
            else:
                r["z_" + f] = None


def main():
    axes, rows = load()
    zscores(axes, rows)
    print(f"\n{'棋手':<6}{'标签':<4}{'年代':<6}"
          + "".join(f"{f:>9}" for f in FEATS))
    print("—" * (16 + 9 * len(FEATS)))
    for cn, r in sorted(rows.items(), key=lambda kv: (kv[1]["tag"], -kv[1]["mid"])):
        print(f"{cn:<6}{r['tag']:<4}{int(r['mid']):<6}"
              + "".join(f"{(r[f] if r[f] is not None else float('nan')):>9.2f}" for f in FEATS))
    print(f"\n{'':<16}" + "".join(f"{'z_'+f:>9}" for f in FEATS))
    for cn, r in sorted(rows.items(), key=lambda kv: kv[1]["tag"]):
        print(f"{cn:<6}{r['tag']:<4}{int(r['mid']):<6}"
              + "".join(f"{(r['z_'+f] if r['z_'+f] is not None else float('nan')):>9.2f}" for f in FEATS))

    print("\n== 分组均值（年代内 z） ==")
    groups = {}
    for cn, r in rows.items():
        groups.setdefault(r["tag"], []).append(r)
    for g, arr in sorted(groups.items()):
        parts = []
        for f in FEATS:
            v = [x["z_" + f] for x in arr if x["z_" + f] is not None]
            parts.append(f"{f}={mean(v):+.2f}" if v else f"{f}=n/a")
        print(f"{g:<4}n={len(arr):<2} " + "  ".join(parts))
    json.dump({cn: r for cn, r in rows.items()}, open(os.path.join(WORK, "e11_validate.json"), "w",
              encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\nsaved e11_validate.json")


if __name__ == "__main__":
    main()
