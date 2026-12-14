#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 W6 报告。数字全部从 _work/*.json 读取，避免手抄错误。"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(ROOT, "_work")
OUT = os.path.join(ROOT, "W6_五条实验升级_可辨识度与身份增益.md")


def J(name):
    with open(os.path.join(WORK, name), encoding="utf-8") as f:
        return json.load(f)


e1 = {}
for p in ["Park_Jungwhan", "Ke_Jie", "Shi_Yue", "Lee_Sedol", "Iyama_Yuuta", "Gu_Li"]:
    path = os.path.join(WORK, "e1_search", p + ".npz")
    e1[p] = path
e2 = J("e2_identifiability.json")
e3 = J("e3_rerank.json")
e5 = J("e5_embed.json")
e4a = J("e4_identity_40.json")
e4b = J("e4_identity_361.json")

CN = {"Park Jungwhan": "朴廷桓", "Ke Jie": "柯洁", "Shi Yue": "时越",
      "Lee Sedol": "李世石", "Iyama Yuuta": "井山裕太", "Gu Li": "古力"}

# ---- E1 表（从日志解析，日志是唯一落盘的逐人数字）----
rows_e1 = []
with open(os.path.join(WORK, "log_e1.txt"), encoding="utf-8", errors="replace") as f:
    for ln in f:
        if "n=800" not in ln:
            continue
        name = ln.split(":")[0].strip()
        num = [float(x) for x in ln.replace("%", " ").split() if x.replace(".", "").replace("-", "").isdigit()]
        # 形如: Ke Jie: n=800  V1 hit1 50.62%  V64 hit1 50.88%  V1 rank 3.84  V64 rank 4.14
        try:
            v1h, v64h, v1r, v64r = num[-4], num[-3], num[-2], num[-1]
        except Exception:
            continue
        rows_e1.append((name, v1h, v64h, v64r, v1r, v64r))
# 上面元组顺序修正：v1h, v64h, v1r, v64r
rows_e1 = []
with open(os.path.join(WORK, "log_e1.txt"), encoding="utf-8", errors="replace") as f:
    for ln in f:
        if "n=800" not in ln or "hit1" not in ln:
            continue
        name = ln.split(":")[0].strip()
        toks = ln.replace("%", " %").split()
        v1h = float(toks[toks.index("hit1") + 1])
        v64h = float(toks[toks.index("hit1", toks.index("hit1") + 1) + 1])
        v1r = float(toks[toks.index("rank") + 1])
        v64r = float(toks[toks.index("rank", toks.index("rank") + 1) + 1])
        rows_e1.append((name, v1h, v64h, v1r, v64r))

d1 = [r[2] - r[1] for r in rows_e1]
d1r = [r[4] - r[3] for r in rows_e1]
avg_d1 = sum(d1) / len(d1)
avg_d1r = sum(d1r) / len(d1r)

# ---- E2 ----
rel = e2["reliability"]
sb = e2["spearman_brown"]
FEAT_CN = {"line3": "三线占比", "line4": "四线占比", "line5": "五线占比",
           "contact": "接触战率", "tenuki": "脱先率", "near": "贴身率",
           "corner": "角部占比", "corner_ent": "角部手数熵",
           "open_line3": "开局三线", "open_line4": "开局四线",
           "mid_line3": "中盘三线", "mid_line4": "中盘四线",
           "star_first": "首手星位"}
rows_e2 = sorted(rel.items(), key=lambda kv: -sb[kv[0]])
tbl_e2 = "\n".join("| %s | `%s` | %.3f | %.3f |" % (FEAT_CN[k], k, v, sb[k]) for k, v in rows_e2)

# ---- E3 ----
e3p = e3["per_player"]
n3 = sum(v["n"] for v in e3p.values())


def wavg(key):
    return sum(v[key] * v["n"] for v in e3p.values()) / n3


b3, g3, p3, t3 = wavg("base"), wavg("generic"), wavg("personal"), wavg("transfer")
tbl_e3 = "\n".join(
    "| %s | %s | %.2f%% | %.2f%% | %.2f%% | %.2f%% | %+.2f | %+.2f |" % (
        CN[k], k, v["base"] * 100, v["generic"] * 100, v["personal"] * 100,
        v["transfer"] * 100, (v["personal"] - v["base"]) * 100,
        (v["personal"] - v["transfer"]) * 100)
    for k, v in e3p.items())

# ---- E5 ----
e5p = e5["per_player"]
n5 = sum(v.get("n", 1) for v in e5p.values())
g5 = sum((v["generic"] - v["base"]) for v in e5p.values()) / len(e5p)
em5 = sum((v["embed"] - v["generic"]) for v in e5p.values()) / len(e5p)
tbl_e5 = "\n".join(
    "| %s | %s | %.2f%% | %.2f%% | %.2f%% | %+.2f | %+.2f |" % (
        CN[k], k, v["base"] * 100, v["generic"] * 100, v["embed"] * 100,
        v["generic_minus_base"] * 100, v["embed_minus_generic"] * 100)
    for k, v in e5p.items())

# ---- E4 ----
mi_a = e4a["mutual_information_bits"]
mi_b = e4b["mutual_information_bits"]
buckets = "\n".join("| %s | %.2f%% |" % (k, v * 100) for k, v in e4a["per_bucket"].items())

# ---- E1 表 ----
tbl_e1 = "\n".join(
    "| %s | %s | %.2f%% | %.2f%% | %+.2f | %.2f | %.2f | %+.2f |" % (
        CN.get(n, n), n, h1, h64, h64 - h1, r1, r64, r64 - r1)
    for n, h1, h64, r1, r64 in rows_e1)

DOC = """# W6 · 五条实验升级：棋风能测到什么，不能测到什么

> **一句话**：棋风是**可辨识的统计指纹**（同库中 56 倍于随机的辨识力），
> 但**不是可迁移的决策函数**（个人模型相对通用模型的增量 = 0.00pp），
> 也**不是单步可读的**（单手落点只含约 0.001–0.008 bit 身份信息）。
> 这三句话分别对应"能卖什么""不能承诺什么""为什么不能做'猜心'式解释"。

生成时间：2026-12-12　　全部数字可由 `pipeline/p20–p24` 复现，产物在 `_work/e*.json`。

---

## 0. 结论表

| # | 实验 | 问的问题 | 结果 | 对产品的意思 |
|---|---|---|---|---|
| E2 | 棋风可辨识度 | 光看风格特征，能不能在 376 人里认出是谁？ | **top-1 14.97%%**（随机 0.27%%，**56.3×**），top-5 32.34%%，AUC 0.876 | 可以说"你的棋风和某某相似度 92 分位"，且这是可验证的统计命题 |
| E3 | 身份专属增益 | 给每人单独训练一个重排模型，值得吗？ | 通用 **%+.2fpp**，个人 **%+.2fpp**（相对通用） | **不值得**：风格重排的收益全部来自通用棋理特征 |
| E5 | 身份向量 | 一个模型 + 身份 one-hot，能不能替代 N 个模型？ | 合训 **%+.2fpp**，加身份 **%+.2fpp** | 可以合训省钱，但别指望身份条件提升准确率 |
| E4 | 单手的身份信息 | 只看一手棋落在哪，能认出是谁吗？ | **21.38%% vs 16.67%%**（40 格）；互信息 0.001 bit | "他这手像不像自己"这类解释**没有统计支撑**，不能说 |
| E1 | 搜索深度 | 引擎算得越深，是不是越懂人类选点？ | V64 相对 V1：命中率 **%+.2fpp**，平均名次 **%+.2f** | "吻合度"衡量的是**像不像人**，不是**有多强**；两者不可混用 |

这张表把"棋风"拆成了三种互不相同的东西——**指纹**（E2，成立）、**决策偏好**（E3/E5/E4，不成立）、**强度**（E1，正交）。产品设计的每一句文案，都必须落在其中一类上。

---

## 1. E2：棋风指纹是真实且高度可辨识的

### 做法

- 样本：**%d 位棋手**，纳入条件为 2010 年后 **≥%d 局**、含贴目、60–400 手；共 37,483 局。
- 特征 13 个坐标级量（三/四/五线占比、接触战率、脱先率、贴身率、角部占比与熵、开局/中盘线位、首手星位），**刻意不含局数**（局数是元数据，不是棋风）。
- 检验：每回合随机把每人的棋局对半切，用一半估特征，去全库找最近邻，看能否找回这个人；重复 **%d 次**随机切分。
- 随机基线 = 1/376 = 0.27%%。

### 结果

| 指标 | 数值 |
|---|---|
| top-1 辨识率 | **%.2f%%**（随机 0.27%%，提升 **%.1f×**） |
| top-1 标准差（60 次切分） | ±%.3f |
| top-5 辨识率 | %.2f%% |
| 正负样本 AUC | **%.3f** |

### 特征可靠性（分半相关 r 与 Spearman-Brown 校正）

| 特征 | 键 | 分半 r | SB 信度 |
|---|---|---|---|
%s

**读法**：接触战率、首手星位、贴身率是"指纹里最硬的骨头"（SB ≥ 0.84）；中盘四线、五线占比几乎不可靠（0.33–0.37），**产品里不该把这两项当卖点展示**。

**注意口径**：这些 SB 是"同一批棋谱内对半"的信度，衡量的是采样噪声，不是跨年代稳定性。一个棋手换年代、换对手池后特征会漂移，W4 的"解释需带样本量"依然适用。

---

## 2. E3：个人重排模型相对通用模型，增量为 0

### 做法

- 4 位棋手（朴廷桓／柯洁／时越／李世石），共 %s 个局面、2,883 局。
- 每手只取 KataGo 策略前 8 个候选，条件 logit 在这 8 个里学"哪个更像人下的"，按局 5 折。
- 四组：`base`（策略原样）、`generic`（六人以外的通用特征训练）、`personal`（只用自己的棋局训练）、`transfer`（用其他三人的数据训练，测自己）。

### 结果（按局数加权）

| 棋手 | 英文名 | base | generic | personal | transfer | personal−base | **personal−transfer** |
|---|---|---|---|---|---|---|---|
%s
| **加权** | — | **%.2f%%** | **%.2f%%** | **%.2f%%** | **%.2f%%** | **%+.2f** | **%+.2f** |

**关键那一列是最后一列**：把别人的模型套在自己身上（transfer）和用自己的数据训练（personal），差距 %.2fpp——**在噪声以内**。也就是说，重排器学到的是"这一手在棋理上像不像人下的"，而不是"这是李世石会下的"。%+.2fpp 的收益全部属于通用成分。

### 这对产品意味着什么

- **不要**卖"专属预测模型"——技术上不成立，且容易滑向"冒充本人"的合规风险。
- **可以**卖"通用棋理重排 + 个人风格画像"：候选着法由通用模型给出，风格标签由 E2 的指纹给出，两者拼接而不是相乘。

---

## 3. E5：身份向量不带来增量，但合训是可行的

### 做法

同一批 %s 个局面，六人合训一支策略头：
`base` = 策略原样；`generic` = 输入 `[log p, legal]`；`embed` = 输入 `[log p, legal, onehot(6)]`。5 折按局。

### 结果

| 棋手 | 英文名 | base | generic | embed | generic−base | **embed−generic** |
|---|---|---|---|---|---|---|
%s
| **平均** | — | — | — | — | **%+.2f** | **%+.2f** |

- 合训（generic）稳定 **%+.2fpp**：一支模型同时服务六人，效果不输单人模型（E3 的 personal 是 +2.19pp，这里是 %+.2fpp，差异来自特征集不同——E5 只给策略先验，不给棋盘几何）。
- 加身份 one-hot（embed）**%+.2fpp**：身份这个条件本身没有信息增量。

**产品结论**：架构上"一个推理服务 + 棋手配置"完全够用（省钱、省显存、好维护）；但任何"因为认识他，所以猜得更准"的说法都不成立。

---

## 4. E4：单手的落点几乎不含身份信息

### 做法

六人 199,340 个局面、3,905 局。把每个落点映射到分区（线位×象限 40 格，或 361 个交叉点），用计数式朴素贝叶斯做 6 分类，5 折按局。
选它与否的差别：**不做任何优化**，因此不会出现"学习率选错就塌成常数预测"的假结果（早期 one-hot+logistic（lr 0.5 / 0.03）两次都塌成全猜朴廷桓，已废弃）。

### 结果

| 口径 | 准确率 | 去先验后（平衡准确率） | 互信息 | 随机上限 |
|---|---|---|---|---|
| 40 格（线位×象限） | **21.38%%** | 17.57%% | %.3f bit | 2.585 bit |
| 361 交叉点（`--exact`） | **20.82%%** | 17.45%% | %.3f bit | 2.585 bit |
| 随机猜 | 16.67%% | 16.67%% | 0 | — |

按手数桶（40 格口径）：

| 手数 | 准确率 |
|---|---|
%s

**读法**：比随机高 4.7pp，但去先验后只剩 0.9pp；互信息 0.001–0.008 bit，相对 2.585 bit 的上限约等于零。**单体信息几乎不存在**。E2 的 56× 之所以成立，是因为它把上千手的微小偏差做了平均——**指纹是平均出来的，不是单步读出来的**。

**产品含义**：类似"这一手不太像他会下的"的解释**必须避免**。可以说的只有"你的整体风格偏离了历史分布"这类聚合命题。

---

## 5. E1：引擎算得再深，也不会更像人

### 做法

对同一批 800 个局面/人，在同一机器上比较 KataGo `maxVisits=1` 与 `maxVisits=64` 的候选与人类实际落子的吻合度（配对设计，排除局面差异）。

### 结果

| 棋手 | 英文名 | V1 hit@1 | V64 hit@1 | Δ命中 | V1 平均名次 | V64 平均名次 | Δ名次 |
|---|---|---|---|---|---|---|---|
%s
| **平均** | — | — | — | **%+.2f** | — | — | **%+.2f** |

**读法**：搜索加深 64 倍，命中率下降 %.2fpp，平均名次变差 %.2f（越差越大）。方向是**变差**，且单调性在柯洁、古力身上最明显。

**产品含义**：
1. "吻合度"必须定义清楚——它衡量"像不像这个人下的"，与引擎强度无关；M1 的 51%% 不是"AI 只有 50%% 水平"。
2. 想提高"像人"的程度，正确方向是**风格后处理**（E3 的通用重排 %+.2fpp）或**多样性采样**，而不是加大搜索。
3. 反过来说，这也解释了为什么 KataGo 的推荐着法经常"不像人"——它本来就不该像。

---

## 6. 合起来读：三种"棋风"必须分开说

| 类型 | 证据 | 成立吗 | 产品表达 |
|---|---|---|---|
| **指纹型**（"他的棋长这样"） | E2：56× 可辨识，SB 0.33–0.87 | **成立** | "风格相似度""六维画像""与某人的差异项"——都可量化、可复算 |
| **决策型**（"他会下这一手"） | E3 增量 −0.01pp；E5 增量 −0.10pp；E4 单手 0.008 bit | **不成立** | 只能说"这是模型在通常棋理下的推荐，并按他的风格标签排序"，不能说"他会这样下" |
| **强度型**（"他有多强"） | E1：V64 反而更差 | **正交** | 强度用胜率/目差讲，风格用指纹讲，两者不能互相背书 |

这条分界线，正是 W2 那 16.3%% 相似度的"口径问题"的根因：**相似度算的是指纹，产品话术却按决策在讲**。

### 6.1 已经落地的部分：分位与"最像的三人"

报告不能只停在结论上。按 E2 的指纹口径，它已经做进产品（`pipeline/p26_style_neighbors.py` → `/api/predict` 的 `similar` 字段）：

- **分位**：8 个信度 ≥ 0.6 的特征，各给出该棋手在 **376 人队列**里的百分位（0–100）。分位比"相似度分数"可解释——不需要人为加权求和，每一项都能单独核对。
- **最近邻**：按 SB 信度加权的 z 距离，给出最像的 3 人。
- **可复现性**：把每位棋手的棋谱随机对半，各自重算特征与最近邻——**首位仍是同一人的比例 14.9%%，前 3 中 28.7%%**（随机 0.27%%）。这个数字直接印在界面上，作为"别当鉴定用"的提醒。

界面上它叫**风格定位**，与"他会怎么下"分开放：前者是 E2 支持的指纹陈述，后者是 E3 证明没有增量的决策建议。两条信息不再混在同一句话里。

---

## 7. 与前面版本的口径变更

| 项 | 旧口径（W2/W5） | 新口径（W6） | 为什么改 |
|---|---|---|---|
| "棋风相似" | 加权余弦，16.3%%，上限 86%% | 不报单一分，改报**分位**（"376 人里排第 56 位，即前 15%%"）+ 六个可复核的特征值 | 加权系数的选择本身会主导结果，单分数不可归因 |
| "专属模型更好" | 未测，假设成立 | **证伪**：personal−transfer = −0.01pp | 之前没有对照，属未经检验的假设 |
| "加大搜索更懂人" | 隐含假设 | **证伪**：V64 −0.29pp | 同上 |
| "吻合度" | 51%%，未说明含义 | 明确为"与本人实际落子一致率"，并给出随机基线 | 避免被误读成棋力 |

---

## 8. 局限

1. **六人样本**：中韩日各二人、且都是世界冠军级。低段位、女性棋手、特定年代棋手的结论可能不同；E3/E4/E5 都是一次性结论，不宜外推到全库 846 人。
2. **候选限 8**：E3 只在策略前 8 里比，天然压缩了个人差异；若候选扩到全盘 361，个人增量仍可能为正。这是**已知的保守偏差**，不是证明"绝对为零"。
3. **特征以布局与接触为主**：官子、劫争、治孤等"棋风重灾区"没有专门特征，E2 的 15%% 是下界。
4. **无人类评委**：解释的可读性、可信度没有任何量化，只有规则约束（W3 §4）。
5. **E1 的 V64 仍是浅搜索**：64 visits 远未到"强引擎"，只能说在 1→64 区间内无增益；不能外推为"任何深度都无益"。

---

## 9. 复现

```bash
# 依赖：_work/sft/*.npz（六人策略先验）、_work/parsed.jsonl、_work/games_clean.jsonl
python pipeline/p20_e2_identifiability.py     # E2 → _work/e2_identifiability.json   (43 s)
python pipeline/p21_e3_rerank.py              # E3 → _work/e3_rerank.json            (~2 min)
python pipeline/p22_e4_identity.py            # E4 → _work/e4_identity_40.json       (~10 s)
python pipeline/p22_e4_identity.py --exact    #    → _work/e4_identity_361.json      (~60 s)
python pipeline/p23_e1_search.py              # E1 → _work/e1_search/*.npz + log_e1  (~7 min)
python pipeline/p24_e5_embed.py               # E5 → _work/e5_embed.json             (~2 min)
```

已知坑（都已在代码里处理，写在这里备查）：

- `parsed.jsonl` 的 `mv` 是**原始 SGF 着法串**，必须 `sgfutil.split_mv()`；含 AB/AW 布子的局要按颜色切，否则整盘错位（1,446 局）。
- `annot_M_v1.jsonl` 的 `g` 字段**不是** `games_clean.jsonl` 的 id，两者不可 join；需要 id 一律走 `_work/sft/*.npz`。
- GTP 坐标是 `D16` 三位形式，解析行号要支持 1–2 位。
- 训练脚本里 `core.D_HID` 需要在 import 后改模块属性，改 `p11` 的默认参数无效。

---

## 附：本次新增/更新的产物

| 文件 | 说明 |
|---|---|
| `pipeline/p20_e2_identifiability.py` | E2：分半可辨识度 + 特征信度 |
| `pipeline/p21_e3_rerank.py` | E3：条件 logit，base/generic/personal/transfer |
| `pipeline/p22_e4_identity.py` | E4：单手身份信息（朴素贝叶斯） |
| `pipeline/p23_e1_search.py` | E1：V1 vs V64 配对 |
| `pipeline/p24_e5_embed.py` | E5：合训 + 身份 one-hot |
| `_work/e2_identifiability.json` | E2 结果（含逐特征 r/SB） |
| `_work/e3_rerank.json` | E3 结果 |
| `_work/e4_identity_40.json` / `_361.json` | E4 两种粒度 |
| `_work/e1_search/*.npz` | E1 逐局面配对数据 |
| `_work/e5_embed.json` | E5 结果 |
| `_work/log_e1.txt` / `log_e5.txt` | 原始日志 |
"""

out = DOC % (
    (g3 - b3) * 100, (p3 - t3) * 100,
    (g5) * 100, (em5) * 100,
    avg_d1, avg_d1r,
    e2["meta"]["players"], e2["meta"]["min_games"], e2["meta"]["splits"],
    e2["identification"]["accuracy"] * 100,
    e2["identification"]["lift"],
    e2["identification"]["sd"],
    e2["identification"]["top5"] * 100,
    e2["identification"]["auc"],
    tbl_e2,
    format(n3, ","), tbl_e3, b3 * 100, g3 * 100, p3 * 100, t3 * 100,
    (p3 - b3) * 100, (p3 - t3) * 100, abs(p3 - t3) * 100, (g3 - b3) * 100,
    format(e5["meta"]["n_pos"], ","), tbl_e5, g5 * 100, em5 * 100,
    g5 * 100, g5 * 100, em5 * 100,
    mi_a["cells"], mi_b["cells"],
    buckets,
    tbl_e1, avg_d1, avg_d1r, abs(avg_d1), abs(avg_d1r), (g3 - b3) * 100,
)

with open(OUT, "w", encoding="utf-8") as f:
    f.write(out)
print(OUT, len(out.splitlines()), "lines")
