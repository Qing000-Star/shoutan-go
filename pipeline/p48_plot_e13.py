#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E13 图：标签 vs 薄棋率（z）。

横轴 = 薄棋率 w1r 的年代内 z（左 = 厚，右 = 薄）。
每行一位有公认评价的棋手，颜色 = 标签。灰带 = 全库 ±1σ。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(HERE, "..", "_shots")

W, H = 1080, 660
L, R, T, B = 210, 250, 92, 70
FONT = "'Microsoft YaHei','Noto Sans CJK SC','PingFang SC',sans-serif"
COLOR = {"厚势": "#1d4ed8", "实地": "#b45309", "战斗": "#b91c1c",
         "稳健": "#475569", "轻灵": "#047857"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    d = json.load(open(os.path.join(WORK, "e13_validate.json"), encoding="utf-8"))
    rows = [c for c in d["labels"] if c.get("found") and c.get("z_w1r") is not None]
    rows.sort(key=lambda c: c["z_w1r"])
    pw, ph = W - L - R, H - T - B
    rh = ph / max(1, len(rows))
    lo, hi = -3.4, 2.0

    def sx(v):
        return L + (v - lo) / (hi - lo) * pw

    out = []
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
    out.append(f'<rect width="{W}" height="{H}" fill="#fbfaf7"/>')
    out.append(f'<text x="{L}" y="42" font-family="{FONT}" font-size="19" font-weight="700" fill="#1b1b1b">'
               f'「厚」的实测：标签 vs 薄棋率</text>')
    out.append(f'<text x="{L}" y="66" font-family="{FONT}" font-size="12.5" fill="#6b6b6b">'
               f'薄棋率 = 每一手「自己只剩 1 气的块」占己方块数的比例；横轴是年代内 z（左厚右薄）</text>')

    # 灰带 ±1σ / ±2σ
    out.append(f'<rect x="{sx(-1)}" y="{T - 8}" width="{sx(1) - sx(-1)}" height="{ph + 16}" fill="#eceae4" opacity=".75"/>')
    out.append(f'<rect x="{sx(-2)}" y="{T - 8}" width="{sx(-1) - sx(-2)}" height="{ph + 16}" fill="#f3f1ec" opacity=".75"/>')
    out.append(f'<rect x="{sx(1)}" y="{T - 8}" width="{sx(2) - sx(1)}" height="{ph + 16}" fill="#f3f1ec" opacity=".75"/>')
    for v in (-3, -2, -1, 0, 1, 2):
        out.append(f'<line x1="{sx(v)}" y1="{T - 8}" x2="{sx(v)}" y2="{T + ph + 8}" '
                   f'stroke="{"#c9c6bd" if v == 0 else "#e4e1d9"}" stroke-width="{1.4 if v == 0 else 1}"/>')
        out.append(f'<text x="{sx(v)}" y="{T + ph + 28}" text-anchor="middle" font-family="{FONT}" '
                   f'font-size="11" fill="#8a8a8a">{v:+d}σ</text>')

    for i, c in enumerate(rows):
        y = T + rh * (i + 0.5)
        col = COLOR.get(c["tag"], "#475569")
        z = c["z_w1r"]
        out.append(f'<text x="{L - 14}" y="{y + 4.5}" text-anchor="end" font-family="{FONT}" '
                   f'font-size="13.5" fill="#262626">{esc(c["cn"])}</text>')
        out.append(f'<text x="{L - 14}" y="{y + 18}" text-anchor="end" font-family="{FONT}" '
                   f'font-size="9.5" fill="#9a9a9a">{esc(c["ro"])}</text>')
        out.append(f'<line x1="{L}" y1="{y}" x2="{sx(z)}" y2="{y}" stroke="{col}" stroke-width="1.2" opacity=".35"/>')
        out.append(f'<circle cx="{sx(z)}" cy="{y}" r="5.4" fill="{col}"/>')
        out.append(f'<text x="{sx(z) + 11}" y="{y + 4}" font-family="{FONT}" font-size="11.5" '
                   f'fill="{col}">{z:+.2f}</text>')

    # 图例
    x = W - R + 22
    y = T + 6
    out.append(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="11.5" fill="#6b6b6b">标签</text>')
    for j, (tag, col) in enumerate(COLOR.items()):
        yy = y + 24 + j * 22
        out.append(f'<circle cx="{x + 5}" cy="{yy - 4}" r="4.4" fill="{col}"/>')
        out.append(f'<text x="{x + 18}" y="{yy}" font-family="{FONT}" font-size="12" fill="#3a3a3a">{tag}</text>')

    # 右侧结论
    y2 = T + 150
    out.append(f'<text x="{x}" y="{y2}" font-family="{FONT}" font-size="11.5" fill="#6b6b6b">读法</text>')
    lines = ["三位「厚势」全部落在", "左侧 −1.1σ 以外；", "「战斗」多在 0 以上。", "",
             "「厚」测得出来，", "它是「很少被叫吃」，", "不是「多下中腹」。"]
    for j, s in enumerate(lines):
        out.append(f'<text x="{x}" y="{y2 + 22 + j * 19}" font-family="{FONT}" font-size="12" '
                   f'fill="{"#1b1b1b" if s else "#1b1b1b"}">{s}</text>')

    out.append(f'<text x="{L}" y="{H - 22}" font-family="{FONT}" font-size="10.5" fill="#a09c92">'
               f'数据：从 5.75 万局里每人最多抽 25 局，共重放 1.48 万局；分半信度 0.45，局数少时跳动大。</text>')
    out.append("</svg>")
    p = os.path.join(OUT, "e13_thick.svg")
    open(p, "w", encoding="utf-8").write("\n".join(out))
    print(p, len(rows))


if __name__ == "__main__":
    main()
