#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E14 图：哑铃图 —— 「数手数」的攻击率 vs 「数收益」的攻击提子。

左端空心 = E13 紧气攻率（招法计数）的年代内 z；
右端实心 = E14 每次攻击的提子收益 z。
两点之间的连线就是「换了口径之后，这个人挪了多远」。
加藤正夫是唯一的反向大跳：−0.60 → +0.94。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
OUT = os.path.join(HERE, "..", "_shots")

W, H = 1080, 768
L, R, T, B = 220, 262, 92, 86
FONT = "'Microsoft YaHei','Noto Sans CJK SC','PingFang SC',sans-serif"
COLOR = {"厚势": "#1d4ed8", "实地": "#b45309", "战斗": "#b91c1c",
         "稳健": "#475569", "轻灵": "#047857"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def main():
    a = {c["ro"]: c for c in json.load(
        open(os.path.join(WORK, "e13_validate.json"), encoding="utf-8"))["labels"]
        if c.get("found")}
    b = {c["ro"]: c for c in json.load(
        open(os.path.join(WORK, "e14_validate.json"), encoding="utf-8"))["labels"]
        if c.get("found")}
    rows = []
    for ro in a:
        if ro in b and a[ro].get("z_attack") is not None and b[ro].get("z_cap") is not None:
            rows.append(dict(cn=b[ro]["cn"], ro=ro, tag=b[ro]["tag"],
                             z_atk=a[ro]["z_attack"], z_cap=b[ro]["z_cap"]))
    rows.sort(key=lambda c: -c["z_cap"])
    pw, ph = W - L - R, H - T - B
    rh = ph / max(1, len(rows))
    lo, hi = -2.3, 2.3

    def sx(v):
        return L + (v - lo) / (hi - lo) * pw

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<rect width="{W}" height="{H}" fill="#fbfaf7"/>',
           f'<text x="{L}" y="40" font-family="{FONT}" font-size="19" font-weight="700" fill="#1b1b1b">'
           f'数手数 vs 数收益：「攻」的两种量法</text>',
           f'<text x="{L}" y="64" font-family="{FONT}" font-size="12.5" fill="#6b6b6b">'
           f'空心 = 紧气攻频率（E13，招法计数）；实心 = 每次攻击的提子收益（E14）。横轴为年代内 z</text>']

    out.append(f'<rect x="{sx(-1)}" y="{T - 8}" width="{sx(1) - sx(-1)}" height="{ph + 16}" fill="#eeebe3" opacity=".8"/>')
    for v in (-2, -1, 0, 1, 2):
        out.append(f'<line x1="{sx(v)}" y1="{T - 8}" x2="{sx(v)}" y2="{T + ph + 8}" '
                   f'stroke="{"#a8a49a" if v == 0 else "#e0dcd3"}" stroke-width="{1.3 if v == 0 else 1}"/>')
        out.append(f'<text x="{sx(v)}" y="{T + ph + 28}" text-anchor="middle" font-family="{FONT}" '
                   f'font-size="11" fill="#8a8a8a">{v:+d}σ</text>')

    for i, c in enumerate(rows):
        y = T + rh * (i + 0.5)
        col = COLOR.get(c["tag"], "#475569")
        x1, x2 = sx(c["z_atk"]), sx(c["z_cap"])
        out.append(f'<text x="{L - 16}" y="{y + 3}" text-anchor="end" font-family="{FONT}" '
                   f'font-size="13" fill="#262626">{esc(c["cn"])}</text>')
        out.append(f'<text x="{L - 16}" y="{y + 17}" text-anchor="end" font-family="{FONT}" '
                   f'font-size="9.5" fill="#9a9a9a">{c["tag"]}</text>')
        out.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{col}" '
                   f'stroke-width="2.2" opacity=".45"/>')
        out.append(f'<circle cx="{x1}" cy="{y}" r="5.6" fill="#fbfaf7" stroke="{col}" stroke-width="1.9"/>')
        out.append(f'<circle cx="{x2}" cy="{y}" r="5.6" fill="{col}"/>')
    # 加藤单独标注
    for c in rows:
        if c["ro"] == "Kato Masao":
            y = T + rh * (rows.index(c) + 0.5)
            out.append(f'<text x="{sx(c["z_cap"]) + 11}" y="{y + 16}" font-family="{FONT}" '
                       f'font-size="10.5" fill="#b91c1c" font-weight="700">唯一反向大跳</text>')

    x = W - R + 20
    out.append(f'<text x="{x}" y="{T + 2}" font-family="{FONT}" font-size="11.5" fill="#6b6b6b">读法</text>')
    lines = ["计数口径下，", "加藤 −0.60σ，", "看着不像攻击型。",
             "", "换成「攻完之后", "拿到多少子」，", "他是 +0.94σ。", "",
             "他不多叫吃，", "但叫吃之后", "有东西拿。", "",
             "厚势三人、实地两人", "全在左侧；", "战斗型除刘昌赫", "外全在右侧。"]
    for j, s in enumerate(lines):
        out.append(f'<text x="{x}" y="{T + 26 + j * 19}" font-family="{FONT}" font-size="12" fill="#1b1b1b">{s}</text>')

    out.append(f'<text x="{L}" y="{H - 26}" font-family="{FONT}" font-size="10.5" fill="#a09c92">'
               f'数据：1.48 万局重放，每人最多 25 局；攻击 = 敌块从气≥3 掉到气≤2 且未被提；'
               f'收益 = 其后 16 手内攻击方提子数。分半信度 0.46。</text>')
    out.append("</svg>")
    p = os.path.join(OUT, "e14_attack.svg")
    open(p, "w", encoding="utf-8").write("\n".join(out))
    print(p, len(rows))


if __name__ == "__main__":
    main()
