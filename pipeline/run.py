"""统一入口：把 s6/s7/s8/s9 与 app 服务收在一个命令里，并维护数据清单。

用法（在 D:\\新建文件夹 下）：
  python pipeline/run.py status                  # 看 _work 里各产物的状态
  python pipeline/run.py audit                   # 校对着法标注与断点文件，修掉半截数据
  python pipeline/run.py annot --layer M         # 继续跑棋风标注（可断点续跑）
  python pipeline/run.py features                # 由标注聚合出棋风特征表
  python pipeline/run.py eval                    # 留出集上比"引擎先验 vs 棋风重排"
  python pipeline/run.py reliability             # 分半信度
  python pipeline/run.py manifest                # 重建 _work/MANIFEST.json
  python pipeline/run.py serve --port 8765       # 起本地对弈服务

所有子命令共用这里的路径定义，产物名与 schema 见《数据字典.md》。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPELINE = os.path.join(ROOT, "pipeline")
WORK = os.path.join(ROOT, "_work")
ENG = os.path.join(ROOT, "engine")
KATAGO = os.path.join(ENG, "katago.exe")
MODEL = os.path.join(ENG, "b18c384.bin.gz")
ANA_CFG = os.path.join(ENG, "analysis_s1.cfg")

PY = sys.executable


def load_s6():
    """s6 里有唯一的 pick_turns / split_mv 实现，这里直接借用，避免两套规则漂移。"""
    spec = importlib.util.spec_from_file_location("s6_annotate", os.path.join(PIPELINE, "s6_annotate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
            if limit and f.tell() > limit:
                break
    return h.hexdigest()[:16]


def engine_version():
    try:
        p = subprocess.run([KATAGO, "version"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
        for line in (p.stdout or "").splitlines():
            if "KataGo" in line:
                return line.strip()
    except Exception:
        pass
    return "unknown"


def count_lines(path):
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, "rb") as f:
        for _ in f:
            n += 1
    return n


# ---------------------------------------------------------------- audit
def cmd_audit(args):
    tag = args.tag
    annot = args.annot or os.path.join(WORK, f"annot_{tag}.jsonl")
    done_path = os.path.join(WORK, f"annot_{tag}.done")
    if not os.path.exists(annot):
        sys.exit(f"没有找到 {annot}")

    s6 = load_s6()
    mv = s6.load_moves()
    layer = tag.split("_")[0]

    def expected(gid):
        n = len(s6.split_mv(mv.get(gid, "")))
        return len(s6.pick_turns(n, layer)) if n else 0

    counts = Counter()
    unknown = set()
    for line in open(annot, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            g = json.loads(line).get("g")
        except json.JSONDecodeError:
            continue
        if g not in mv:
            unknown.add(g)
            continue
        counts[g] += 1

    expected_of = {g: expected(g) for g in counts}
    complete = {g for g in counts if expected_of[g] > 0 and counts[g] >= expected_of[g]}
    partial = {g: (counts[g], expected_of[g]) for g in counts
               if 0 < counts[g] < expected_of[g]}
    # 半截局整局丢掉（续跑会重算）；超出的重复行截到应有条数
    seen, keep, dup = Counter(), [], 0
    for line in open(annot, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line:
            continue
        try:
            g = json.loads(line).get("g")
        except json.JSONDecodeError:
            continue
        if g not in complete:
            continue
        seen[g] += 1
        if seen[g] <= expected_of[g]:
            keep.append(line)
        else:
            dup += 1

    done = set()
    if os.path.exists(done_path):
        done = {l.strip() for l in open(done_path, encoding="utf-8") if l.strip()}
    complete = {g for g in counts if counts[g] >= expected(g) and expected(g) > 0}
    partial = {g: (counts[g], expected(g)) for g in counts if 0 < counts[g] < expected(g)}
    new_done = complete - done

    if args.fix:
        with open(annot, "w", encoding="utf-8") as f:
            f.write("\n".join(keep) + "\n")
        with open(done_path, "a", encoding="utf-8") as f:
            for g in sorted(new_done):
                f.write(g + "\n")

    print(f"标注文件 {os.path.basename(annot)}")
    print(f"  行数 {sum(counts.values())} / 局数 {len(counts)} / 断点已记 {len(done)}")
    print(f"  已完整 {len(complete)}，其中未记入断点 {len(new_done)}")
    print(f"  半截局 {len(partial)}，重复行 {dup}，未知局 {len(unknown)}")
    if partial and args.fix:
        print(f"  半截局已从标注里剔除，下次续跑会重算：{list(partial)[:5]}")
    if not args.fix and (partial or new_done):
        print("  → 加 --fix 执行修正")
    return 0


# ---------------------------------------------------------------- annot
def cmd_annot(args):
    cmd = [PY, os.path.join(PIPELINE, "s6_annotate.py"),
           "--layer", args.layer, "--visits", str(args.visits), "--chunk", str(args.chunk)]
    if args.limit:
        cmd += ["--limit", str(args.limit)]
    if args.cfg:
        cmd += ["--cfg", args.cfg]
    print("$", " ".join(cmd), flush=True)
    rc = subprocess.call(cmd, cwd=ROOT)
    if rc == 0:
        cmd_meta(args)
    return rc


def cmd_meta(args):
    tag = f"{args.layer}_v{args.visits}"
    annot = os.path.join(WORK, f"annot_{tag}.jsonl")
    done_path = os.path.join(WORK, f"annot_{tag}.done")
    meta = dict(
        artifact=os.path.basename(annot),
        layer=args.layer,
        visits=args.visits,
        points_rule={"A": "前 50 手逐手", "M": "开局 10 点 + 全局均匀 14 点",
                     "B": "每局 8 点", "C": "全局逐手"}.get(args.layer, ""),
        include_policy=args.layer in ("A", "M"),
        engine=engine_version(),
        model=os.path.basename(MODEL),
        model_sha16=sha256(MODEL),
        config=os.path.basename(ANA_CFG),
        config_sha16=sha256(ANA_CFG),
        queries=count_lines(annot),
        games_complete=count_lines(done_path),
        updated=time.strftime("%Y-%m-%d %H:%M:%S"),
        note="按 gid 断点续跑；同一局面重复 query 会被 audit 去重",
    )
    path = os.path.join(WORK, f"annot_{tag}.meta.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"  meta → {path}")
    return 0


# ---------------------------------------------------------------- 其它步骤
def _run(script, argv):
    cmd = [PY, os.path.join(PIPELINE, script)] + argv
    print("$", " ".join(cmd), flush=True)
    return subprocess.call(cmd, cwd=ROOT)


def cmd_features(args):
    rc = _run("s7_features.py", ["--annot", args.annot] if args.annot else [])
    if rc == 0:
        path = os.path.join(WORK, "style_feats.json")
        doc = json.load(open(path, encoding="utf-8"))
        meta = dict(artifact="style_feats.json", players=len(doc.get("players") or {}),
                    annot=os.path.basename(args.annot) if args.annot else "annot_M_v1.jsonl",
                    updated=time.strftime("%Y-%m-%d %H:%M:%S"),
                    schema="meta/population/players[name]{hit1,mean_rank,line3-5,star_first,pt,pt_tot,z,...}")
        with open(os.path.join(WORK, "style_feats.meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        print(f"  棋手 {meta['players']} 位 → {path}")
    return rc


def cmd_eval(args):
    return _run("s8_eval.py", [])


def cmd_reliability(args):
    return _run("s9_reliability.py", [])


def cmd_strength(args):
    return _run("s10_strength.py", ["--games", str(args.games), "--tiers", args.tiers])


def cmd_tilt(args):
    return _run("s11_tilt.py", ["--sub", str(args.sub), "--iters", str(args.iters)])


# ---------------------------------------------------------------- manifest
ROLES = {
    "games_norm.jsonl": ("清洗后对局主表", "每局一行：id/日期/黑白/棋院/贴目/手数"),
    "parsed.jsonl": ("SGF 解析结果", "id + mv 字符串（含 AB/AW）+ 尺寸/贴目原文"),
    "games_clean.jsonl": ("训练用对局", "2010+ 且 120–400 手"),
    "dropped.jsonl": ("被剔除的对局", "带 reason"),
    "bad_ids.json": ("非法着法清单", "s3 输出，按原因分类"),
    "strength.json": ("强度标定", "三档 visits 下引擎首选与人类着法的重合率"),
    "style_feats.json": ("棋风特征表", "players/population，M1 服务加载"),
    "style_feats_holdout.json": ("留出集特征", "crc32(id)%10==0 的局不参与"),
    "eval_style.json": ("留出集评估", "base vs style 的 hit1/hit3/mrr"),
    "reliability.json": ("分半信度", "各指标 pearson 与 Spearman-Brown"),
    "annot_M_v1.jsonl": ("M 层标注", "每行一个局面：g/t/pv/top/pr/rk/ent"),
    "annot_M_v1.done": ("M 层断点", "已完成的 gid，一行一个"),
    "s3_legality.json": ("合法性汇总", "各原因计数与样本"),
    "s4_spec.json": ("建模语料口径", "年份/手数筛选与缺失率"),
    "annot_sample.jsonl": ("标注小样", "350 行，s6 --limit 3 试跑产物"),
    "tilt.json": ("学习式形状偏好", "全局 w；服务端 predict 叠乘 exp(w·f)"),
    "MANIFEST.json": ("本清单", "所有产物的一览"),
    "style_neighbors.json": ("风格近邻与信度", "376 人相似度、分半信度、参照均值"),
    "e2_identifiability.json": ("E2 实验", "376 选 1 身份辨识：14.97%"),
    "e2_identifiability_withn.json": ("E2 实验", "带样本量的对照版"),
    "e3_rerank.json": ("E3 实验", "身份专属重排：+1.73pp"),
    "e4_identity.json": ("E4 实验", "身份信息量：何时可辨识"),
    "e4_identity_40.json": ("E4 实验", "40 格粗网格变体"),
    "e4_identity_361.json": ("E4 实验", "361 点精确变体"),
    "e5_embed.json": ("E5 实验", "身份嵌入：泛化 +1.10pp"),
    "e7_pressure.json": ("E7 实验", "压力局面下的个性显形"),
    "e8_atari_tenuki.json": ("E8 实验", "被叫吃时的脱先/弃子倾向（样本不足，已由 E9 取代）"),
    "e9_tenuki_stable.json": ("E9 实验", "弃子率：197 人、106 万次决策、分半 SB 0.87"),
    "e9b_tenuki_resid.json": ("E9b 实验", "扣掉棋院/年代/棋力后的残差与区间"),
    "e10c_variants.json": ("E10 表征网格", "7 种 token 配方 × NB"),
    "e10d_sgd.json": ("E10 判别式", "logistic 5 折：11.8% / 20.6%"),
    "e10e_prior.json": ("E10 先验", "年份与对手共现只加 0.5pp"),
    "e10f_agg.json": ("E10 聚合", "同人多局平均不涨"),
    "E10_棋风辨识上限.md": ("E10 报告", "单局辨识天花板与产品含义"),
    "E10_辨识.svg": ("E10 图", "辨识阶梯（对数轴）"),
    "E9_弃子率稳定性.md": ("E9 报告", "从 45–73% 的噪声收敛到 45.8%±2.6pp"),
    "E9b_残差分析.md": ("E9b 报告", "控制后仍可分 98/196 人"),
    "E9_弃子率.svg": ("E9 图", "甘蔗图：每人 95% 后验区间"),
    "E9b_残差.svg": ("E9b 图", "原始率 vs 残差散点"),
    "sft_head_cv_Lee_Sedol.json": ("SFT 试点", "李世石专属头 5 折"),
    "sft_head_cv_Ke_Jie.json": ("SFT 试点", "柯洁专属头 5 折"),
    "sft_head_cv_ctx.json": ("SFT 试点", "上下文头（近 40 手）"),
    "sft_head_cv_np.json": ("SFT 试点", "总体基线头"),
    "sft_head_np.json": ("SFT 试点", "无身份基线的对照头"),
}


APP_ROLES = {
    "server.py": ("对弈服务", "5 个端点：players/predict/compare/ai/games/review"),
    "index.html": ("对弈页", "选棋手、下棋、他会怎么下、对比"),
    "review.html": ("复盘室", "选局 → 整局逐手分析 → 回放"),
    "board.js": ("棋盘内核", "GoGame 规则 + BoardView 渲染"),
    "main.js": ("对弈页前端", "状态机、请求、解释面板"),
    "review.js": ("复盘室前端", "选局、回放、手顺表"),
    "app.css": ("样式", "纸感色板；对弈页与复盘室共用"),
    "chart.js": ("复盘图表", "胜率曲线 + 失分榜弹层"),
    "players.html": ("棋手库", "846 位建档棋手"),
    "players.js": ("棋手库前端", "筛选、抽屉档案、相似棋手"),
    "pressure.py": ("压力特征", "叫吃/脱先/弃子的逐手标注"),
}


ROOT_ROLES = {
    "run.py": ("一键启动", "自检 → 选端口 → 起服务 → 开浏览器；缺件降级"),
    "start.bat": ("双击入口", "Windows 下检查 Python 后调用 run.py"),
    "README.md": ("使用说明", "快速开始、三页用法、常见问题、边界"),
    "数据与授权声明.md": ("合规声明", "数据来源、模拟边界、引擎许可、隐私"),
    "接口.md": ("接口契约", "前端与二次开发的 API 说明"),
    "数据字典.md": ("落盘格式", "每个产物的字段与口径"),
}

PIP_ROLES = {
    "smoke_test.py": ("端到端验收", "临时起服务，打 12 个接口，12/12 即交付"),
    "p28_atari_tenuki.py": ("E8 弃子率旧版", "只数新造叫吃、单一比率，后由 E9 取代"),
    "p29_tenuki_stable.py": ("E9 重放", "1,064,953 次叫吃决策，random half + 年代拆分"),
    "p30_tenuki_stats.py": ("E9 统计", "经验贝叶斯、SB 信度、甘蔗图"),
    "p31_tenuki_resid.py": ("E9b 残差", "扣棋院/年代/棋力后再看个体差异"),
    "p32_id_dataset.py": ("E10 样本", "一方着手序列 + 13 项手征 → id_ds.npz"),
    "p33_id_eval.py": ("E10 质心", "手征 / ngram / 融合 的类质心余弦"),
    "p34_id_nb.py": ("E10 朴素贝叶斯", "20 手见顶的单局辨识"),
    "p35_id_variants.py": ("E10 表征网格", "1/2/3 元组、阶段截断、开局指纹"),
    "p36_id_lr.py": ("E10 SGD 早期版", "逐样本更新，慢，已由 p37 取代"),
    "p37_id_sgd.py": ("E10 判别式", "批量 SGD 多项 logistic"),
    "p38_id_prior.py": ("E10 先验", "年份候选集 + 对手共现"),
    "p39_id_agg.py": ("E10 聚合", "同人多局平均与秩融合"),
    "p40_plot_ident.py": ("E10 图", "辨识阶梯，对数轴"),
    "p41_style_axes.py": ("E11 落点轴", "三线/四线/中腹/接触/散度，全库 664 人"),
    "p42_web_style.py": ("E11 网上评价", "360 搜索摘要 + 关键词粗归类"),
    "p43_validate.py": ("E11 交叉验证", "人工标签 + 年代内 z + 分组比对"),
    "p44_fight.py": ("E11 战斗轴", "跟手率 / 缠斗度（接触后连续应手）"),
    "p45_plot_e11.py": ("E11 图", "数据轴 vs 网上评价散点"),
    "p46_thick.py": ("E13 棋形", "重放数气：薄棋率 / 叫吃 / 紧气攻，670 人"),
    "p47_validate.py": ("E13 验证", "分半信度 + 年代 z + 标签对照"),
    "p48_plot_e13.py": ("E13 图", "标签 vs 薄棋率"),
    "p49_attack_payoff.py": ("E14 攻击收益", "紧气后 16 手的提子/击杀/脱困"),
    "p50_validate_attack.py": ("E14 验证", "分半信度、年代 z、标签对照"),
    "p51_plot_e14.py": ("E14 图", "数手数 vs 数收益 哑铃图"),
    "p52_attack_outcome.py": ("E15 结局分布", "吃/被反击/逃/未分晓 四分类"),
    "p53_validate_outcome.py": ("E15 验证", "两个窗口的四类比例信度"),
    "p54_plot_e15.py": ("E15 图", "攻击各指标信度对比"),
    "p55_layout_axes.py": ("E16 布局口味", "前 12 手角部点位占比"),
    "p56_validate_layout.py": ("E16 验证", "星/小目/三三 信度与年代 z"),
    "p57_plot_e16.py": ("E16 图", "布局构成 100% 堆叠条"),
    "p58_layout_struct.py": ("E17 布局结构", "占角后点三三/小飞挂/守角"),
    "p59_validate_struct.py": ("E17 验证", "分半信度与年代内 z"),
    "p60_plot_e17.py": ("E17 图", "点三三率按年曲线"),
}


def cmd_manifest(args):
    rows = []
    for name in sorted(os.listdir(WORK)):
        path = os.path.join(WORK, name)
        if not os.path.isfile(path):
            continue
        if not name.endswith((".json", ".jsonl", ".done", ".out", ".txt", ".md", ".svg")):
            continue
        if name.startswith("q_"):
            continue          # 引擎中间产物，不列入
        if name.startswith(("pb_", "log_", "_")):
            continue          # 线程压测 / 运行日志 / 调试临时
        if name.startswith(("pv_", "rv.")):
            continue          # 探针产物
        role, desc = ROLES.get(name, ("", ""))
        rows.append(dict(
            file=name,
            bytes=os.path.getsize(path),
            rows=count_lines(path) if name.endswith((".jsonl", ".done", ".txt")) else None,
            modified=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path))),
            role=role or ("元信息" if name.endswith(".meta.json") else ""),
            desc=desc,
        ))
    appdir = os.path.join(ROOT, "app")
    for name in sorted(os.listdir(appdir)):
        path = os.path.join(appdir, name)
        if not os.path.isfile(path) or name.startswith("_"):
            continue
        role, desc = APP_ROLES.get(name, ("", ""))
        rows.append(dict(
            file="app/" + name,
            bytes=os.path.getsize(path),
            rows=None,
            modified=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path))),
            role=role,
            desc=desc,
        ))
    for name, (role, desc) in ROOT_ROLES.items():
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            continue
        rows.append(dict(
            file=name,
            bytes=os.path.getsize(path),
            rows=count_lines(path) if name.endswith(".md") else None,
            modified=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path))),
            role=role, desc=desc,
        ))
    for name, (role, desc) in PIP_ROLES.items():
        path = os.path.join(PIPELINE, name)
        if not os.path.isfile(path):
            continue
        rows.append(dict(
            file="pipeline/" + name,
            bytes=os.path.getsize(path),
            rows=count_lines(path),
            modified=time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path))),
            role=role, desc=desc,
        ))
    man = dict(updated=time.strftime("%Y-%m-%d %H:%M:%S"), root=ROOT, artifacts=rows)
    out = args.out or os.path.join(WORK, "MANIFEST.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    print(f"{len(rows)} 个产物 → {out}")
    for r in rows:
        print(f"  {r['file']:<26} {r['bytes']/1e6:8.1f} MB  {r['rows'] if r['rows'] is not None else '':>8}  {r['role']}")
    return 0


def cmd_status(args):
    man_path = os.path.join(WORK, "MANIFEST.json")
    if not os.path.exists(man_path):
        return cmd_manifest(args)
    man = json.load(open(man_path, encoding="utf-8"))
    print(f"清单更新于 {man['updated']}")
    for r in man["artifacts"]:
        print(f"  {r['file']:<26} {r['bytes']/1e6:8.1f} MB  {r['role']}")
    done = os.path.join(WORK, "annot_M_v1.done")
    if os.path.exists(done):
        print(f"\nM 层已完成 {count_lines(done)} 局 / 目标 36,362 局")
    return 0


def cmd_serve(args):
    cmd = [PY, os.path.join(ROOT, "app", "server.py"), "--port", str(args.port)]
    print("$", " ".join(cmd), flush=True)
    return subprocess.call(cmd, cwd=os.path.join(ROOT, "app"))


def main():
    ap = argparse.ArgumentParser(description="围棋棋手风格模拟 —— 统一入口")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("audit", help="校对标注文件与断点")
    p.add_argument("--tag", default="M_v1")
    p.add_argument("--annot", default="")
    p.add_argument("--fix", action="store_true")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("meta", help="重写标注的元信息")
    p.add_argument("--layer", default="M")
    p.add_argument("--visits", type=int, default=1)
    p.set_defaults(func=cmd_meta)

    p = sub.add_parser("annot", help="跑 KataGo 标注（可续跑）")
    p.add_argument("--layer", default="M")
    p.add_argument("--visits", type=int, default=1)
    p.add_argument("--chunk", type=int, default=1000)
    p.add_argument("--limit", type=int, default=0, help="只跑 N 局，用于验证续跑")
    p.add_argument("--cfg", default="")
    p.set_defaults(func=cmd_annot)

    p = sub.add_parser("features", help="聚合成棋风特征")
    p.add_argument("--annot", default="")
    p.set_defaults(func=cmd_features)

    p = sub.add_parser("eval", help="留出集评估")
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("strength", help="三档强度与人类着法重合率")
    p.add_argument("--games", type=int, default=30)
    p.add_argument("--tiers", default="80,400,1600")
    p.set_defaults(func=cmd_strength)

    p = sub.add_parser("tilt", help="学习式形状偏好（需 numpy）")
    p.add_argument("--sub", type=int, default=3)
    p.add_argument("--iters", type=int, default=150)
    p.set_defaults(func=cmd_tilt)

    p = sub.add_parser("reliability", help="分半信度")
    p.set_defaults(func=cmd_reliability)

    p = sub.add_parser("manifest", help="重建产物清单")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("status", help="查看产物状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("serve", help="启动本地对弈服务")
    p.add_argument("--port", type=int, default=8765)
    p.set_defaults(func=cmd_serve)

    args = ap.parse_args()
    sys.exit(args.func(args) or 0)


if __name__ == "__main__":
    main()
