#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E9 统计层：把「弃子率」从看着大做到量得准

输入 _work/_e9_counts.json（p29 生成）
输出 _work/e9_tenuki_stable.json / E9_弃子率稳定性.md / E9_弃子率.svg
"""
import csv
import json
import math
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
ROSTER = os.path.join(HERE, "..", "棋手库_v1.csv")
IN = os.path.join(WORK, "_e9_counts.json")
OUT = os.path.join(WORK, "e9_tenuki_stable.json")
MD = os.path.join(WORK, "E9_弃子率稳定性.md")
SVG = os.path.join(WORK, "E9_弃子率.svg")

METS = (("any", 0, "全部叫吃"), ("ge2", 1, "≥2 子"), ("ge3", 2, "≥3 子"))


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


def sb(r):
    return 2 * r / (1 + r) if r > -1 else None


def eb_fit(rows, met):
    ys, vs = [], []
    for r in rows:
        n, k = r[met]["n"], r[met]["k"]
        if n < 200:
            continue
        p = k / n
        ys.append(logit(p))
        vs.append(1.0 / (n * max(p * (1 - p), 1e-4)))
    ys, vs = np.array(ys), np.array(vs)
    mu = float(np.average(ys, weights=1 / vs))
    tau2 = float(max(0.0, np.var(ys) - np.mean(vs)))
    return mu, tau2, float(np.mean(vs))


def shrink(p, n, mu, tau2):
    y = logit(p)
    v = 1.0 / (n * max(p * (1 - p), 1e-4))
    w = tau2 / (tau2 + v) if tau2 > 0 else 0.0
    ystar = mu + w * (y - mu)
    sd = math.sqrt(v * w) if w > 0 else math.sqrt(v)
    return sigmoid(ystar), sigmoid(ystar - 1.96 * sd), sigmoid(ystar + 1.96 * sd)


def reliability(rows, tag):
    out = {}
    for th in (20, 40, 80, 150):
        xs, ys = [], []
        for r in rows:
            if r["%s_nA" % tag] >= th and r["%s_nB" % tag] >= th:
                xs.append(r["%s_kA" % tag] / r["%s_nA" % tag])
                ys.append(r["%s_kB" % tag] / r["%s_nB" % tag])
        if len(xs) < 8:
            continue
        rr = float(np.corrcoef(xs, ys)[0, 1])
        out[str(th)] = dict(n=len(xs), r=round(rr, 3), sb=round(sb(rr), 3))
    return out


def svg_chart(players, pop, path):
    """甘蔗图：每人一个点 + 95% 区间，按收缩值从高到低。"""
    ps = [p for p in players if p["n"] >= 200]
    ps.sort(key=lambda p: -p["post"])
    W, H = 1180, 820
    L, R, T, B = 92, 250, 62, 66
    lo = min(p["lo"] for p in ps) - 0.004
    hi = max(p["hi"] for p in ps) + 0.004
    def X(v):
        return L + (v - lo) / (hi - lo) * (W - L - R)
    def Y(i):
        return T + (i + 0.5) * (H - T - B) / len(ps)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W, H, W, H),
           '<rect width="%d" height="%d" fill="#faf9f6"/>' % (W, H),
           '<text x="%d" y="26" font-size="14" fill="#2b2620">弃子率（被叫吃后脱先）· 每人 95%% 后验区间</text>' % L,
           '<text x="%d" y="44" font-size="11" fill="#7a7468">%d 位棋手 · 每人 ≥200 次叫吃决策 · 按收缩值排序</text>'
           % (L, len(ps))]
    step = 0.02
    v = math.ceil(lo / step) * step
    while v <= hi:
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e8e4da"/>' % (X(v), T, X(v), H - B))
        out.append('<text x="%.1f" y="%d" font-size="11" fill="#7a7468" text-anchor="middle">%d%%</text>'
                   % (X(v), H - B + 18, round(v * 100)))
        v += step
    out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#9a8f7a" stroke-dasharray="4 4"/>'
               % (X(pop), T, X(pop), H - B))
    out.append('<text x="%.1f" y="%d" font-size="11" fill="#4a4438" text-anchor="middle">均值 %.1f%%</text>'
               % (X(pop), H - B + 38, pop * 100))
    for i, p in enumerate(ps):
        y = Y(i)
        col = "#2f5d50" if p["label"] == "偏高" else ("#8a5a44" if p["label"] == "偏低" else "#8c867a")
        out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.1" opacity="0.5"/>'
                   % (X(p["lo"]), y, X(p["hi"]), y, col))
        out.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="%s"/>' % (X(p["post"]), y, col))
    x0 = W - R + 14
    out.append('<text x="%d" y="96" font-size="11" fill="#7a7468">偏高 5 位</text>' % x0)
    for i in range(5):
        p = ps[i]
        out.append('<text x="%d" y="%d" font-size="12" fill="#2f5d50">%s</text>' % (x0, 116 + i * 20, p["name_cn"]))
        out.append('<text x="%d" y="%d" font-size="12" fill="#4a4438" text-anchor="end">%.1f%%</text>'
                   % (W - 18, 116 + i * 20, p["post"] * 100))
    yb = H - B - 112
    out.append('<text x="%d" y="%d" font-size="11" fill="#7a7468">偏低 5 位</text>' % (x0, yb))
    for i in range(5):
        p = ps[-5 + i]
        out.append('<text x="%d" y="%d" font-size="12" fill="#8a5a44">%s</text>' % (x0, yb + 20 + i * 20, p["name_cn"]))
        out.append('<text x="%d" y="%d" font-size="12" fill="#4a4438" text-anchor="end">%.1f%%</text>'
                   % (W - 18, yb + 20 + i * 20, p["post"] * 100))
    out.append('<text x="%d" y="%d" font-size="11" fill="#7a7468">绿=显著偏高　棕=显著偏低　灰=与均值不可分</text>'
               % (L, H - 14))
    out.append("</svg>")
    open(path, "w", encoding="utf-8").write("\n".join(out))


def main():
    raw = json.load(open(IN, encoding="utf-8"))
    names = {}
    with open(ROSTER, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            names[r["name_ro"]] = r.get("name_cn") or r["name_ro"]

    rows = []
    for p, d in raw.items():
        A = (d.get("A") or [0] * 6) + [0] * 6
        B = (d.get("B") or [0] * 6) + [0] * 6
        E0 = (d.get("E0") or [0] * 6) + [0] * 6
        E1 = (d.get("E1") or [0] * 6) + [0] * 6
        row = dict(name=p, name_cn=names.get(p, p))
        for met, lo, _ in METS:
            def cut(h):
                return (sum(h[2 * i] for i in range(lo, 3)),
                        sum(h[2 * i + 1] for i in range(lo, 3)))
            na, ka = cut(A)
            nb_, kb_ = cut(B)
            e0n, e0k = cut(E0)
            e1n, e1k = cut(E1)
            n = na + nb_
            k = ka + kb_
            row[met] = dict(n=n, k=k, rate=(k / n if n else None),
                            nA=na, kA=ka, nB=nb_, kB=kb_,
                            n0=e0n, k0=e0k, n1=e1n, k1=e1k)
            row["%s_nA" % met], row["%s_kA" % met] = na, ka
            row["%s_nB" % met], row["%s_kB" % met] = nb_, kb_
        if row["any"]["n"] < 200:
            continue
        rows.append(row)

    rel_half, rel_era = {}, {}
    for met, _, _ in METS:
        rel_half[met] = reliability(rows, met)
        # 跨年代
        out = {}
        for th in (20, 40, 80, 150):
            xs, ys = [], []
            for r in rows:
                m = r[met]
                if m["n0"] >= th and m["n1"] >= th:
                    xs.append(m["k0"] / m["n0"])
                    ys.append(m["k1"] / m["n1"])
            if len(xs) < 8:
                continue
            rr = float(np.corrcoef(xs, ys)[0, 1])
            out[str(th)] = dict(n=len(xs), r=round(rr, 3), sb=round(sb(rr), 3))
        rel_era[met] = out

    # 主指标：any
    N = sum(r["any"]["n"] for r in rows)
    K = sum(r["any"]["k"] for r in rows)
    pop = K / N
    pop_lo, pop_hi = wilson(K, N)
    mu, tau2, vbar = eb_fit(rows, "any")
    for r in rows:
        m = r["any"]
        post, lo, hi = shrink(m["rate"], m["n"], mu, tau2)
        r["post"], r["lo"], r["hi"] = round(post, 4), round(lo, 4), round(hi, 4)
        r["raw"] = round(m["rate"], 4)
        r["n"] = m["n"]
        r["label"] = "偏高" if lo > pop else ("偏低" if hi < pop else "无差异")
    sep = [r for r in rows if r["label"] != "无差异"]

    print("players %d  decisions %d  population %.4f [%.4f,%.4f]"
          % (len(rows), N, pop, pop_lo, pop_hi), flush=True)
    print("EB mu=%.3f tau2=%.5f  sd=%.4f (=%.2fpp)"
          % (mu, tau2, math.sqrt(tau2), math.sqrt(tau2) * 0.25 * 100), flush=True)
    print("SB any: half %s | era %s"
          % (rel_half["any"].get("40", {}).get("sb"), rel_era["any"].get("40", {}).get("sb")), flush=True)
    print("separated from mean: %d/%d" % (len(sep), len(rows)), flush=True)

    out = dict(metric="叫吃后脱先率（对手新造叫吃、且救得了；全部子数）",
               population=dict(rate=round(pop, 4), lo=round(pop_lo, 4), hi=round(pop_hi, 4),
                               n=N, k=K),
               eb=dict(mu_logit=round(mu, 4), tau2=round(tau2, 5),
                       sd_pp=round(math.sqrt(tau2) * 0.25 * 100, 2)),
               reliability=dict(split_half=rel_half, across_era=rel_era),
               players=[dict(name=r["name"], name_cn=r["name_cn"], n=r["n"],
                             raw=r["raw"], post=r["post"], lo=r["lo"], hi=r["hi"],
                             label=r["label"],
                             ge2=dict(n=r["ge2"]["n"], raw=round(r["ge2"]["rate"], 4)),
                             ge3=dict(n=r["ge3"]["n"], raw=round(r["ge3"]["rate"], 4)))
                        for r in sorted(rows, key=lambda x: -x["post"])])
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT, flush=True)

    svg_chart(rows, pop, SVG)
    print("wrote", SVG, flush=True)

    # 报告
    ps = sorted(rows, key=lambda r: -r["post"])
    L = ["# E9 · 弃子率：把「看着大」做成「量得准」\n",
         "样本：clean 集里双方至少一人属档案的 48,715 局，1,509,154 次「对手新造叫吃」事件，"
         "剔除救不了的强制局面（14.7%%）后 %d 个决策；%d 位棋手每人 ≥200 个决策。\n" % (N, len(rows)),
         "## 结论先行\n",
         "1. 人群「叫吃后脱先」率 **%.1f%%**（95%% CI %.1f–%.1f%%）。" % (pop * 100, pop_lo * 100, pop_hi * 100),
         "2. 个体真实差异很小：跨人标准差约 **%.1f 个百分点**（±1σ）。" % (math.sqrt(tau2) * 0.25 * 100),
         "3. 但**非常可复现**：分半信度 SB = **%.3f**，跨年代（2016 前 vs 后）SB = **%.3f**。"
         % (rel_half["any"].get("40", {}).get("sb"), rel_era["any"].get("40", {}).get("sb")),
         "4. 95%% 区间与人群均值可分者：**%d / %d** 人（偏高 %d，偏低 %d）。\n"
         % (len(sep), len(rows), sum(1 for r in sep if r["label"] == "偏高"),
            sum(1 for r in sep if r["label"] == "偏低")),
         "## 两头的人（按收缩值）\n",
         "| 棋手 | 决策数 | 原始 | 收缩 | 95% CI | 判定 |", "|---|---|---|---|---|---|"]
    for r in ps[:8] + ps[-8:]:
        L.append("| %s %s | %d | %.1f%% | %.1f%% | %.1f–%.1f%% | %s |"
                 % (r["name_cn"], r["name"], r["n"], r["raw"] * 100, r["post"] * 100,
                    r["lo"] * 100, r["hi"] * 100, r["label"]))
    L += ["", "## 分指标信度（Spearman-Brown）\n",
          "| 指标 | 分半 SB | 跨年代 SB | 判定 |", "|---|---|---|---|"]
    for met, _, label in METS:
        h = rel_half[met].get("40", {}).get("sb")
        e = rel_era[met].get("40", {}).get("sb")
        verdict = "个体可用" if (h or 0) >= 0.7 and (e or 0) >= 0.65 else (
            "只能分层" if (h or 0) >= 0.5 else "不够稳")
        L.append("| %s | %s | %s | %s |" % (label, h, e, verdict))
    L += ["", "> 大块（≥3 子）脱先率看着差异大，但每人只有几百次决策，SB 只有 0.43；"
          "把全部叫吃都算进来，决策数上万，差异变小却站得住了。",
          "> 图：`_work/E9_弃子率.svg`（每人 95% 后验区间）。"]
    open(MD, "w", encoding="utf-8").write("\n".join(L))
    print("wrote", MD, flush=True)


if __name__ == "__main__":
    main()
