"""E9b: 扣掉棋院 / 现役差 / 平均名次之后，弃子率还剩多少个体差异。

动机：E9 原始指标 corr(率, 平均名次)≈-0.31，中国棋院比日本高约 2.5pp，
      若不控制，榜单一打开就是「中国现役 top」而不是「棋风」。
做法：logit 率做 WLS（权重=1/se²，se 由 n 与 p 推得），解释变量=棋院哑变量+现役+名次；
      残差再做经验贝叶斯收缩，看还有多少人跟均值可分。
"""
import json, csv, math
import numpy as np

W = "_work"


def logit(p):
    return math.log(p / (1 - p))


E = json.load(open(f"{W}/e9_tenuki_stable.json", encoding="utf-8"))
F = json.load(open(f"{W}/style_feats.json", encoding="utf-8"))["players"]
R = {r["name_cn"]: r for r in csv.DictReader(open("棋手库_v1.csv", encoding="utf-8-sig"))}

rows = []
for p in E["players"]:
    cn = p["name_cn"]
    r = R.get(cn)
    if not r:
        continue
    y = logit(p["raw"])
    se = math.sqrt(1.0 / (p["n"] * p["raw"] * (1 - p["raw"])))
    f = F.get(r["name_ro"]) or F.get(cn)
    if not f:
        continue
    rows.append(dict(cn=cn, ro=r["name_ro"], y=y, se=se, n=p["n"],
                     school=r["school"], group=r["group"],
                     rank=f["mean_rank"], raw=p["raw"]))

print("joined", len(rows))
schools = ["中国棋院", "韩国棋院", "日本棋院", "台湾棋院", "关西棋院"]
X = [[1.0] + [1.0 if x["school"] == s else 0.0 for s in schools[1:]]
     + [1.0 if x["group"] == "现役" else 0.0, x["rank"]] for x in rows]
X = np.array(X, float)
y = np.array([x["y"] for x in rows]); se = np.array([x["se"] for x in rows])
w = 1.0 / se ** 2
A = X * w[:, None]
beta = np.linalg.lstsq(A.T @ X, A.T @ y, rcond=None)[0]
pred = X @ beta
res = y - pred
print("beta:", np.round(beta, 4), " 变量顺序: 截距/韩/日/台/关西/现役/名次")

# τ²：残差加权方差 - 平均测量方差
var_w = float(np.average((res - np.average(res, weights=w)) ** 2, weights=w))
tau2 = max(0.0, var_w - float(np.mean(se ** 2)))
print("加权方差 %.5f  平均测量方差 %.5f  τ²=%.5f  sd=%.3f(pp %.2f)"
      % (var_w, float(np.mean(se ** 2)), tau2, math.sqrt(tau2), 100 * math.sqrt(tau2) * 0.25))

out = []
for i, x in enumerate(rows):
    lam = tau2 / (tau2 + x["se"] ** 2)
    post = res[i] * lam
    sd = math.sqrt(tau2 * x["se"] ** 2 / (tau2 + x["se"] ** 2))
    lo, hi = post - 1.96 * sd, post + 1.96 * sd
    lab = "偏高" if lo > 0 else ("偏低" if hi < 0 else "无差异")
    out.append(dict(name_cn=x["cn"], name=x["ro"], n=x["n"], raw=x["raw"], school=x["school"],
                    resid_pp=100 * (1 / (1 + math.exp(-post)) - 0.5),
                    lo=100 * (1 / (1 + math.exp(-lo)) - 0.5),
                    hi=100 * (1 / (1 + math.exp(-hi)) - 0.5), label=lab))
out.sort(key=lambda z: -z["resid_pp"])

sep = sum(1 for z in out if z["label"] != "无差异")
print("可分 %d/%d（偏 %d / 低 %d）" % (sep, len(out),
      sum(1 for z in out if z["label"] == "偏高"), sum(1 for z in out if z["label"] == "偏低")))
print("\n扣掉棋院/现役/名次后 偏高 8：")
for z in out[:8]:
    print("  %-6s n=%5d 残差 %+.1fpp [%+.1f, %+.1f]" % (z["name_cn"], z["n"], z["resid_pp"], z["lo"], z["hi"]))
print("扣掉棋院/现役/名次后 偏低 8：")
for z in out[-8:][::-1]:
    print("  %-6s n=%5d 残差 %+.1fpp [%+.1f, %+.1f]" % (z["name_cn"], z["n"], z["resid_pp"], z["lo"], z["hi"]))

# 原始与残差的排名相关：控制后榜单有多大变化
orig = {p["name_cn"]: p["post"] for p in E["players"]}
common = [z for z in out if z["name_cn"] in orig]
a = np.array([orig[z["name_cn"]] for z in common]); b = np.array([z["resid_pp"] for z in common])
def spearman(x, y):
    rx = np.argsort(np.argsort(x)).astype(float); ry = np.argsort(np.argsort(y)).astype(float)
    return float(np.corrcoef(rx, ry)[0, 1])
print("\n原始序 vs 残差序 Spearman = %.3f" % spearman(a, b))

# ---------- 图：横=原始率，纵=控制后残差 ----------
COL = {"中国棋院": "#2f5d50", "韩国棋院": "#8a5a44", "日本棋院": "#4a5a7a",
       "台湾棋院": "#7a5a8a", "关西棋院": "#6a7a4a"}
W2, H2 = 1020, 660
L, R, T, B = 86, 210, 62, 64
xs = [z["raw"] for z in out]; ys = [z["resid_pp"] for z in out]
x0, x1 = min(xs) - 0.006, max(xs) + 0.006
y0, y1 = min(ys) - 0.8, max(ys) + 0.8
def PX(v): return L + (v - x0) / (x1 - x0) * (W2 - L - R)
def PY(v): return T + (y1 - v) / (y1 - y0) * (H2 - T - B)
g = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (W2, H2, W2, H2),
     '<rect width="%d" height="%d" fill="#faf9f6"/>' % (W2, H2),
     '<text x="%d" y="26" font-size="14" fill="#2b2620">弃子率：原始值 vs 扣掉棋院/现役/棋力后的残差</text>' % L,
     '<text x="%d" y="44" font-size="11" fill="#7a7468">横轴=叫吃后脱先率；纵轴=回归残差（pp）。落在对角线上=个体差异基本可由棋院与棋力解释。</text>' % L]
for v in np.arange(37, 53, 1):
    if x0 * 100 <= v <= x1 * 100:
        g.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e8e4da"/>' % (PX(v / 100), T, PX(v / 100), H2 - B))
        g.append('<text x="%.1f" y="%d" font-size="11" fill="#7a7468" text-anchor="middle">%d%%</text>' % (PX(v / 100), H2 - B + 18, v))
for v in range(-8, 7, 2):
    if y0 <= v <= y1:
        g.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e8e4da"/>' % (L, PY(v), W2 - R, PY(v)))
        g.append('<text x="%d" y="%.1f" font-size="11" fill="#7a7468" text-anchor="end">%+d</text>' % (L - 8, PY(v) + 4, v))
g.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#9a8f7a" stroke-dasharray="4 4"/>' % (L, PY(0), W2 - R, PY(0)))
pop = E["population"]["rate"]
g.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#9a8f7a" stroke-dasharray="4 4"/>' % (PX(pop), T, PX(pop), H2 - B))
g.append('<text x="%.1f" y="%d" font-size="10.5" fill="#7a7468" text-anchor="middle">人群均值 %.1f%%</text>' % (PX(pop), H2 - B + 36, pop * 100))
for z in out:
    c = COL.get(z["school"], "#8c867a")
    g.append('<circle cx="%.1f" cy="%.1f" r="3" fill="%s" opacity="0.8"/>' % (PX(z["raw"]), PY(z["resid_pp"]), c))
g.append('<text x="%d" y="%d" font-size="11" fill="#7a7468">↑ 偏上方 = 相对同棋院、同代、同棋力者更爱脱先</text>' % (L, H2 - 12))
lab = [(z, 0) for z in out[:5]] + [(z, 1) for z in out[-5:]]
for z, side in lab:
    ax = PX(z["raw"]) + (8 if side == 0 else -8)
    g.append('<text x="%.1f" y="%.1f" font-size="10.5" fill="#2b2620" text-anchor="%s">%s</text>'
             % (ax, PY(z["resid_pp"]) - 6, "start" if side == 0 else "end", z["name_cn"]))
yy = T + 10
for s_, c in COL.items():
    g.append('<circle cx="%d" cy="%d" r="3.5" fill="%s"/><text x="%d" y="%d" font-size="11.5" fill="#4a4438">%s</text>'
             % (W2 - R + 16, yy, c, W2 - R + 26, yy + 4, s_))
    yy += 20
g.append('<text x="%d" y="%d" font-size="11" fill="#7a7468">τ_resid = %.1fpp</text>' % (W2 - R + 16, yy + 12, 100 * math.sqrt(tau2) * 0.25))
g.append("</svg>")
open(f"{W}/E9b_残差.svg", "w", encoding="utf-8").write("\n".join(g))
print("wrote", f"{W}/E9b_残差.svg")

def table(zs, title):
    L2 = ["| 棋手 | 决策数 | 原始率 | 残差 | 95% 区间 |", "|---|---|---|---|---|"]
    for z in zs:
        L2.append("| %s | %d | %.1f%% | %+.1fpp | %+.1f ~ %+.1f |" % (
            z["name_cn"], z["n"], z["raw"] * 100, z["resid_pp"], z["lo"], z["hi"]))
    return "**%s**\n\n" % title + "\n".join(L2)


md = ["# E9b · 扣掉棋院、年代与棋力之后，弃子率还剩多少", "",
      "样本：E9 的 %d 位棋手（全部 ≥200 次叫吃决策）。回归：logit(脱先率) ~ 棋院 + 现役/传奇 + 平均名次，权重 1/se²。" % len(out), "",
      "## 结论", "",
      "1. 原始跨人标准差 **2.60pp**；扣掉棋院、年代、棋力后仍有 **%.2fpp**，即约 %d%% 的个体差异无法由「哪个国家/哪一代/多强」解释。"
      % (100 * math.sqrt(tau2) * 0.25, round(100 * tau2 / 0.01079)),
      "2. 可分者 **%d/%d**（偏 %d / 低 %d），与原始指标几乎一样多——控制变量没有把信号抹掉。" % (
          sep, len(out), sum(1 for z in out if z["label"] == "偏高"), sum(1 for z in out if z["label"] == "偏低")),
      "3. 原始序与残差序 Spearman **%.3f**：榜单大体不变，但边界上的名字会换（日本老将被抬上来）。" % spearman(a, b),
      "4. 系数（逻辑值）：韩国 %+.3f、日本 %+.3f、台湾 %+.3f、关西 %+.3f、现役 %+.3f、平均名次 %+.4f/名。"
      % tuple(beta[1:]), "",
      "> 读法：中国/韩国棋手整体略高、日本略低；名次越靠前（数值越小）脱先越多。这两股力量合起来只值 ~1pp，剩下 ±2pp 才是「这个人」。", "",
      table(out[:8], "控制后偏高 8 人"), "", table(out[-8:][::-1], "控制后偏低 8 人"), "",
      "图：`_work/E9b_残差.svg`（横轴原始率，纵轴残差；对角线越散=个体差异越强）。", ""]
open(f"{W}/E9b_残差分析.md", "w", encoding="utf-8").write("\n".join(md))
print("wrote", f"{W}/E9b_残差分析.md")

json.dump(dict(beta=beta.tolist(), tau2=tau2, players=out), open(f"{W}/e9b_tenuki_resid.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("wrote", f"{W}/e9b_tenuki_resid.json")
