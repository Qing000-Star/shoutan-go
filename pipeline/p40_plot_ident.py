#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E10 图表：单局棋风辨识的「阶梯」，横轴对数。"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")

W, H = 1120, 560
L, R, T, B = 300, 90, 86, 76

FONT = "'Microsoft YaHei','Noto Sans CJK SC','PingFang SC',sans-serif"


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    rows = json.load(open(os.path.join(WORK, "e10_rows.json"), encoding="utf-8"))
    vmax = max(r["v"] for r in rows)
    vmin = min(r["v"] for r in rows)
    lo, hi = math.log10(vmin * 0.7), math.log10(vmax * 1.35)
    pw = W - L - R
    ph = H - T - B
    n = len(rows)
    gap = ph / n
    bh = max(14, min(30, gap * 0.56))

    def x_of(v):
        return L + (math.log10(v) - lo) / (hi - lo) * pw

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="{FONT}">',
           f'<rect width="{W}" height="{H}" fill="#fff"/>',
           f'<text x="{L-260}" y="34" font-size="21" font-weight="700" fill="#111">'
           f'单局棋风辨识：376 位棋手里认出「这手是谁下的」</text>',
           f'<text x="{L-260}" y="58" font-size="12.5" fill="#6b7280">'
           f'2010 年后 37,483 局，每局取该方前 20 手；5 折按局切分；随机猜 0.27%</text>']

    for v in (0.3, 1, 3, 10, 30):
        if lo <= math.log10(v) <= hi:
            x = x_of(v)
            out.append(f'<line x1="{x:.1f}" y1="{T-6}" x2="{x:.1f}" y2="{T+ph}" '
                       f'stroke="#e8eaf0" stroke-width="1"/>')
            out.append(f'<text x="{x:.1f}" y="{T+ph+20}" font-size="11" fill="#9aa1ad" '
                       f'text-anchor="middle">{v}%</text>')
    out.append(f'<text x="{L+pw/2:.0f}" y="{T+ph+40}" font-size="12" fill="#6b7280" '
               f'text-anchor="middle">Top-1 命中率（对数轴）</text>')

    for i, r in enumerate(rows):
        cy = T + gap * (i + 0.5)
        x = x_of(r["v"])
        col = r.get("color", "#2563eb")
        out.append(f'<text x="{L-14}" y="{cy+4.5:.1f}" font-size="13.5" fill="#1f2733" '
                   f'text-anchor="end">{esc(r["name"])}</text>')
        out.append(f'<rect x="{L}" y="{cy-bh/2:.1f}" width="{max(x-L,1.5):.1f}" height="{bh:.1f}" '
                   f'rx="3" fill="{col}"/>')
        lab = f'{r["v"]:.1f}%' if r["v"] >= 1 else f'{r["v"]:.2f}%'
        out.append(f'<text x="{x+7:.1f}" y="{cy+4.5:.1f}" font-size="13" font-weight="600" '
                   f'fill="#1f2733">{lab}</text>')
        if r.get("note"):
            out.append(f'<text x="{x+7+len(lab)*8.4:.1f}" y="{cy+4.5:.1f}" font-size="11" '
                       f'fill="#9aa1ad">{esc(r["note"])}</text>')

    xr = x_of(0.2666)
    out.append(f'<line x1="{xr:.1f}" y1="{T-6}" x2="{xr:.1f}" y2="{T+ph}" stroke="#ef4444" '
               f'stroke-width="1.2" stroke-dasharray="4 4"/>')
    out.append(f'<text x="{xr+4:.1f}" y="{T-12}" font-size="11" fill="#ef4444">随机 1/376</text>')
    out.append("</svg>")
    svg = "\n".join(out)
    open(os.path.join(WORK, "E10_辨识.svg"), "w", encoding="utf-8").write(svg)
    print("svg ok", len(svg))


if __name__ == "__main__":
    main()
