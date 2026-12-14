#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E11 图：把「数据测出来的」和「网上说的」画在一张图上。

横轴 = 实地倾向（三线占比的年代内 z），纵轴 = 外势倾向（四线占比的年代内 z）。
灰点是全库 664 人，彩点是有公认评价的 17 人。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(HERE, "..", "_shots")

W, H = 1200, 840
L, R, T, B = 96, 300, 96, 78
FONT = "'Microsoft YaHei','Noto Sans CJK SC','PingFang SC',sans-serif"
COLOR = {"厚势": "#1d4ed8", "实地": "#b45309", "战斗": "#b91c1c", "稳健": "#475569", "轻灵": "#047857"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    rows = json.load(open(os.path.join(WORK, "e11_validate.json"), encoding="utf-8"))
    axes = json.load(open(os.path.join(WORK, "style_axes.json"), encoding="utf-8"))
    pw, ph = W - L - R, H - T - B
    xs = [a["line3"] for a in axes.values() if a.get("line3") is not None]

    # 用全库分布定轴范围（z 已在 p43 里算过，这里用原始值配年代均值也行；
    # 为自洽，直接用 e11_validate 的 z 值画彩点，灰点用同类 z 近似）
    import csv
    from statistics import mean, pstdev
    # 重新算一次全库 z
    buckets = {}
    for a in axes.values():
        d = 0 if (a["y0"] + a["y1"]) / 2 < 1995 else 1 if (a["y0"] + a["y1"]) / 2 < 2005 else 2 if (a["y0"] + a["y1"]) / 2 < 2015 else 3
        buckets.setdefault(d, []).append(a)
    for d, arr in buckets.items():
        for f in ("line3", "line4"):
            v = [x[f] for x in arr if x.get(f) is not None]
            mu, sd = mean(v), pstdev(v) or 1
            for x in arr:
                x["z" + f] = (x[f] - mu) / sd
    pts = [(a["zline3"], a["zline4"]) for a in axes.values() if "zline3" in a]

    def sx(v):
        return L + (v + 3.4) / 6.8 * pw

    def sy(v):
        return T + ph - (v + 3.4) / 6.8 * ph

    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="{L-32}" y="40" font-size="21" font-weight="700" fill="#111">数据测出来的棋风，和网上说的是不是同一回事</text>',
         f'<text x="{L-32}" y="64" font-size="12.5" fill="#6b7280">横轴 实地倾向（三线落子，年代内 z）· 纵轴 外势倾向（四线落子，年代内 z）· 灰点 全库 664 人 · 彩点 有公认评价的 17 人</text>']

    # 网格与零线
    for k in (-3, -2, -1, 0, 1, 2, 3):
        o.append(f'<line x1="{sx(k):.1f}" y1="{T}" x2="{sx(k):.1f}" y2="{T+ph}" stroke="#eef0f3"/>')
        o.append(f'<text x="{sx(k):.1f}" y="{T+ph+20}" font-size="10.5" fill="#9aa1ab" text-anchor="middle">{k:+d}</text>')
        o.append(f'<line x1="{L}" y1="{sy(k):.1f}" x2="{L+pw}" y2="{sy(k):.1f}" stroke="#eef0f3"/>')
        o.append(f'<text x="{L-10}" y="{sy(k)+4:.1f}" font-size="10.5" fill="#9aa1ab" text-anchor="end">{k:+d}</text>')
    o.append(f'<line x1="{sx(0)}" y1="{T}" x2="{sx(0)}" y2="{T+ph}" stroke="#cbd0d6" stroke-dasharray="4 4"/>')
    o.append(f'<line x1="{L}" y1="{sy(0)}" x2="{L+pw}" y2="{sy(0)}" stroke="#cbd0d6" stroke-dasharray="4 4"/>')

    o.append(f'<text x="{L+14}" y="{T+22}" font-size="12" fill="#1d4ed8" opacity=".75">外势 · 模样</text>')
    o.append(f'<text x="{L+pw-14}" y="{T+ph-10}" font-size="12" fill="#b45309" text-anchor="end" opacity=".8">实地 · 取地</text>')

    for x, y in pts:
        o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="2.6" fill="#d5d9de"/>')

    # 彩点 + 名字（右侧列成清单，避免互相压字）
    order = sorted(rows.items(), key=lambda kv: (-kv[1]["z_line4"] if kv[1]["z_line4"] is not None else 0))
    for cn, r in order:
        x, y = r.get("z_line3"), r.get("z_line4")
        if x is None or y is None:
            continue
        c = COLOR[r["tag"]]
        o.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="6.2" fill="{c}" fill-opacity=".92" stroke="#fff" stroke-width="1.4"/>')
    # 右侧清单（按标签分组）
    lx = L + pw + 24
    ly = T + 6
    for g in ("厚势", "实地", "战斗", "轻灵", "稳健"):
        o.append(f'<text x="{lx}" y="{ly}" font-size="12.5" font-weight="700" fill="{COLOR[g]}">{g}</text>')
        ly += 18
        for cn, r in rows.items():
            if r["tag"] != g:
                continue
            z3, z4 = r.get("z_line3"), r.get("z_line4")
            o.append(f'<text x="{lx+2}" y="{ly}" font-size="10.8" fill="#374151">{esc(cn)}'
                     f'<tspan fill="#9aa1ab">{f"  地{z3:+.1f} 势{z4:+.1f}"}</tspan></text>')
            ly += 15
        ly += 8

    o.append(f'<text x="{L}" y="{H-16}" font-size="11" fill="#9aa1ab">同一时代内比较：z=0 是该年代的中位水平，+1 约等于同代前 16%。不按年代标准化，跨代比较会把「现代的接触率」误读成「战斗型」。</text>')
    o.append("</svg>")
    os.makedirs(OUT, exist_ok=True)
    svg = "\n".join(o)
    open(os.path.join(WORK, "E11_棋风验证.svg"), "w", encoding="utf-8").write(svg)
    open(os.path.join(WORK, "E11_棋风验证.html"), "w", encoding="utf-8").write(
        f'<!doctype html><meta charset="utf-8"><body style="margin:0">{svg}</body>')
    print("wrote svg", len(svg))


if __name__ == "__main__":
    main()
