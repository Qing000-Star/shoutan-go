#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E17 图：点三三在 2016 之后变成了另一个游戏。

两条线（点三三率 / 小飞挂率）按年画，2016 竖线标 AlphaGo。
产物 _shots/e17_sansan.svg/.png
"""
import json
import os

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
OUT = os.path.join(WORK, "..", "_shots")

d = json.load(open(os.path.join(WORK, "e17_validate.json"), encoding="utf-8"))
rows = [a for a in d["annual"] if 1996 <= a["year"] <= 2025]
W, H = 940, 470
L, R, T, B = 68, 96, 96, 74
PW, PH = W - L - R, H - T - B


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


ys = [a["year"] for a in rows]
x0, x1 = min(ys), max(ys)


def X(y):
    return L + (y - x0) / (x1 - x0) * PW


def Y(v, vmax):
    return T + PH - v / vmax * PH


vmax = 0.6
p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
     f'font-family="Segoe UI, Microsoft YaHei, sans-serif">',
     f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>',
     f'<text x="32" y="40" font-size="19" font-weight="600" fill="#1c2521">'
     f'点三三：2016 年之后换了一个游戏</text>',
     f'<text x="32" y="64" font-size="12.5" fill="#6d7a71">'
     f'每个角上「对方第一手落在 3-3」的比例，全部对局按年汇总；分半信度 0.905。</text>']

# 网格
for v in (0, .1, .2, .3, .4, .5):
    y = Y(v, vmax)
    p.append(f'<line x1="{L}" y1="{y:.1f}" x2="{L+PW}" y2="{y:.1f}" stroke="#e6e2d8"/>')
    p.append(f'<text x="{L-10}" y="{y+4:.1f}" font-size="10.5" fill="#8a968e" '
             f'text-anchor="end">{v*100:.0f}%</text>')
for y in range(1996, 2026, 5):
    p.append(f'<text x="{X(y):.1f}" y="{T+PH+22}" font-size="10.5" fill="#8a968e" '
             f'text-anchor="middle">{y}</text>')

# 2016 竖线
ag = X(2016)
p.append(f'<line x1="{ag:.1f}" y1="{T-6}" x2="{ag:.1f}" y2="{T+PH}" stroke="#b4483b" '
         f'stroke-width="1.3" stroke-dasharray="4 3"/>')
p.append(f'<text x="{ag+6:.1f}" y="{T+4}" font-size="11" fill="#b4483b">'
         f'AlphaGo vs 李世石（2016.3）</text>')

for key, col, lab, wide in (("knight", "#2f6b4f", "小飞挂", 2.0),
                            ("sansan", "#b0662f", "点三三", 2.6)):
    pts = " ".join(f"{X(a['year']):.1f},{Y(a[key], vmax):.1f}" for a in rows)
    p.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{wide}" '
             f'stroke-linejoin="round" stroke-linecap="round"/>')
    last = rows[-1]
    p.append(f'<text x="{X(last["year"])+9:.1f}" y="{Y(last[key], vmax)+4:.1f}" '
             f'font-size="11.5" font-weight="600" fill="{col}">{lab}</text>')

# 标注关键点
for yr, txt, dy, anc, dx in ((2016, "0.5%", -8, "end", -10),
                             (2018, "12.3%", -10, "middle", 0),
                             (2020, "19.6%", -10, "middle", 0)):
    a = next(x for x in rows if x["year"] == yr)
    p.append(f'<circle cx="{X(yr):.1f}" cy="{Y(a["sansan"], vmax):.1f}" r="3" fill="#b0662f"/>')
    p.append(f'<text x="{X(yr)+dx:.1f}" y="{Y(a["sansan"], vmax)+dy:.1f}" font-size="10.5" '
             f'fill="#8a5a3a" text-anchor="{anc}">{txt}</text>')

p.append(f'<text x="32" y="{H-16}" font-size="10.5" fill="#8a968e">'
         f'数据：57,493 局 / 611 位棋手 / 四个角分别统计，角数 ≥300 的年份才画。</text>')
p.append("</svg>")

os.makedirs(OUT, exist_ok=True)
svg = os.path.join(OUT, "e17_sansan.svg")
open(svg, "w", encoding="utf-8").write("\n".join(p))
print("wrote", svg, "years", len(rows))
