#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E16 图：布局口味 —— 星 / 小目 / 三三 的构成。

每人一条 100% 堆叠横条（角部着手构成），按星位率排序。
底部附两个年代的群体均值，看「小目时代 → 三三回潮」的位移。
产物 _shots/e16_layout.svg/.png
"""
import csv
import json
import os

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
OUT = os.path.join(WORK, "..", "_shots")
W, ROW, LEFT, TOP, BAR = 1000, 30, 150, 104, 620

cn2ro = {}
with open(os.path.join(WORK, "..", "棋手库_v1.csv"), encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        cn2ro[r["name_cn"]] = r["name_ro"]

raw = json.load(open(os.path.join(WORK, "layout_axes.json"), encoding="utf-8"))
val = json.load(open(os.path.join(WORK, "e16_validate.json"), encoding="utf-8"))
labels = [(c["cn"], c["ro"], c["tag"]) for c in val["labels"] if c.get("found")]

COLORS = {"star": "#2f6b4f", "komoku": "#b0662f", "sansan": "#b8a24a",
          "mokuhazushi": "#8c9c8f", "takamoku": "#b9c6bd", "other": "#e3ded2"}
NAMES = {"star": "星", "komoku": "小目", "sansan": "三三",
         "mokuhazushi": "目外", "takamoku": "高目", "other": "其他"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


rows = [(cn, ro, tag) for cn, ro, tag in labels if ro in raw and raw[ro]["star"] >= 0]
rows.sort(key=lambda t: -raw[t[1]]["star"])

cohorts = [("昭和（<1990，15 人）", [0.066, 0.303]), ("当代（2010 后，558 人）", [0.216, 0.255])]
H = TOP + ROW * (len(rows) + 3) + 70

p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
     f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Microsoft YaHei, sans-serif">',
     f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>',
     f'<text x="32" y="40" font-size="19" font-weight="600" fill="#1c2521">'
     f'布局口味：角上那几手放在哪</text>',
     f'<text x="32" y="64" font-size="12.5" fill="#6d7a71">'
     f'前 12 手自己落在角部的着手构成（100%）；武宫 42% 星位、大竹 33% 小目，'
     f'分半信度 0.77 / 0.70。</text>',
     f'<text x="32" y="86" font-size="11.5" fill="#8a968e">'
     f'按星位率排序　·　条形右侧数字为星位率</text>']

x0 = LEFT
for i, (cn, ro, tag) in enumerate(rows):
    d = raw[ro]
    y = TOP + i * ROW
    acc = 0.0
    p.append(f'<text x="{LEFT-12}" y="{y+5}" font-size="12" fill="#1c2521" '
             f'text-anchor="end">{esc(cn)}</text>')
    p.append(f'<text x="{LEFT-12}" y="{y+17}" font-size="9.5" fill="#9aa59d" '
             f'text-anchor="end">{esc(tag)}</text>')
    for k in ("star", "komoku", "sansan", "mokuhazushi", "takamoku", "other"):
        v = d.get(k) or 0
        if v <= 0:
            continue
        w = v * BAR
        p.append(f'<rect x="{x0+acc*BAR:.1f}" y="{y-8}" width="{max(0.6,w):.1f}" height="16" '
                 f'fill="{COLORS[k]}"/>')
        acc += v
    p.append(f'<text x="{x0+BAR+10}" y="{y+5}" font-size="11" font-weight="600" '
             f'fill="#2f6b4f">{d["star"]*100:.0f}%</text>')

ybase = TOP + len(rows) * ROW + 16
p.append(f'<line x1="32" y1="{ybase}" x2="{W-32}" y2="{ybase}" stroke="#ddd8cc"/>')
for j, (nm, vals) in enumerate(cohorts):
    y = ybase + 26 + j * 26
    p.append(f'<text x="{LEFT-12}" y="{y+5}" font-size="11.5" fill="#4b554f" '
             f'text-anchor="end">{esc(nm)}</text>')
    acc = 0.0
    for k, v in zip(("star", "komoku"), vals):
        p.append(f'<rect x="{x0+acc*BAR:.1f}" y="{y-7}" width="{v*BAR:.1f}" height="14" '
                 f'fill="{COLORS[k]}" opacity="0.75"/>')
        acc += v
    p.append(f'<rect x="{x0+acc*BAR:.1f}" y="{y-7}" width="{(1-acc)*BAR:.1f}" height="14" '
             f'fill="#e8e3d7"/>')
    p.append(f'<text x="{x0+BAR+10}" y="{y+5}" font-size="10.5" fill="#6d7a71">'
             f'星 {vals[0]*100:.0f}%　小目 {vals[1]*100:.0f}%</text>')

# 图例
lx = x0
ly = H - 26
for k in ("star", "komoku", "sansan", "mokuhazushi", "takamoku", "other"):
    p.append(f'<rect x="{lx}" y="{ly-9}" width="12" height="12" fill="{COLORS[k]}"/>')
    p.append(f'<text x="{lx+17}" y="{ly+1}" font-size="11" fill="#4b554f">{NAMES[k]}</text>')
    lx += 78
p.append("</svg>")

os.makedirs(OUT, exist_ok=True)
svg = os.path.join(OUT, "e16_layout.svg")
open(svg, "w", encoding="utf-8").write("\n".join(p))
print("wrote", svg, "rows", len(rows), "H", H)
