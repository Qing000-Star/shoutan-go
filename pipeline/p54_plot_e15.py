#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E15 图：为什么「攻击结局四分类」没进产品。

横条对比各攻击指标的分半信度（0.5 以上才算能用），
把 E14 的 cap 与 E15 的四种结局放在一张尺子上。
产物 _shots/e15_reliability.svg/.png
"""
import json
import os

WORK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_work")
OUT = os.path.join(WORK, "..", "_shots")

ROWS = [
    ("紧气攻率 atk_rate", 0.501, "E13"),
    ("提子收益 cap", 0.457, "E14 · 在用"),
    ("近处提子 capn", 0.387, "E14"),
    ("攻击后跟进 follow", 0.369, "E14"),
    ("目标逃掉 p_esc (W30)", 0.314, "E15"),
    ("被反击 p_counter (W30)", 0.314, "E15"),
    ("净效率 net (W30)", 0.233, "E15"),
    ("目标被吃 p_dead (W30)", 0.198, "E15"),
    ("击杀率 kill", 0.160, "E14"),
]
W, ROW, LEFT, TOP, BAR = 900, 44, 196, 96, 330
H = TOP + ROW * len(ROWS) + 60
C_OK, C_LOW, C_TXT, C_DIM = "#2f6b4f", "#b4483b", "#1c2521", "#6d7a71"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
     f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Microsoft YaHei, sans-serif">',
     f'<rect width="{W}" height="{H}" fill="#fbfaf6"/>',
     f'<text x="32" y="40" font-size="19" font-weight="600" fill="{C_TXT}">'
     f'攻击怎么量：分半信度</text>',
     f'<text x="32" y="64" font-size="12.5" fill="{C_DIM}">'
     f'同一批对局随机劈两半，各自算指标，看两半的相关系数；0.5 是「换一半样本还能复现」的门槛。</text>']
x0 = LEFT + BAR
# 轴
p.append(f'<line x1="{x0}" y1="{TOP-10}" x2="{x0}" y2="{H-52}" stroke="#d8d3c7"/>')
for v in (0, .2, .4, .6, .8, 1.0):
    x = x0 + v * BAR
    p.append(f'<line x1="{x:.1f}" y1="{TOP-10}" x2="{x:.1f}" y2="{H-52}" stroke="#e6e2d8"/>')
    p.append(f'<text x="{x:.1f}" y="{H-34}" font-size="10.5" fill="{C_DIM}" '
             f'text-anchor="middle">{v:.1f}</text>')
thr = x0 + 0.5 * BAR
p.append(f'<line x1="{thr:.1f}" y1="{TOP-18}" x2="{thr:.1f}" y2="{H-52}" '
         f'stroke="{C_LOW}" stroke-width="1.4" stroke-dasharray="4 3"/>')
p.append(f'<text x="{thr:.1f}" y="{TOP-24}" font-size="10.5" fill="{C_LOW}" '
         f'text-anchor="middle">0.5 门槛</text>')

for i, (name, v, tag) in enumerate(ROWS):
    y = TOP + i * ROW
    col = C_OK if v >= 0.5 else C_LOW
    w = max(1.5, v * BAR)
    p.append(f'<text x="{LEFT-14}" y="{y+5}" font-size="12.5" fill="{C_TXT}" '
             f'text-anchor="end">{esc(name)}</text>')
    p.append(f'<text x="{LEFT-14}" y="{y+20}" font-size="10" fill="{C_DIM}" '
             f'text-anchor="end">{esc(tag)}</text>')
    p.append(f'<rect x="{x0}" y="{y-9}" width="{w:.1f}" height="20" rx="2" fill="{col}" '
             f'opacity="{0.92 if v >= 0.5 else 0.55}"/>')
    p.append(f'<text x="{W-26}" y="{y+5}" font-size="12" font-weight="600" '
             f'fill="{col}" text-anchor="end">{v:.3f}</text>')

p.append(f'<text x="32" y="{H-10}" font-size="10.5" fill="{C_DIM}">'
         f'样本 14,826 局 / 670 位棋手的同一批对局；E15 的四种结局在同批数据上只有 0.20–0.31，'
         f'窗口从 W16 换到 W30 也救不回来。</text>')
p.append("</svg>")

os.makedirs(OUT, exist_ok=True)
svg = os.path.join(OUT, "e15_reliability.svg")
open(svg, "w", encoding="utf-8").write("\n".join(p))
print("wrote", svg)
