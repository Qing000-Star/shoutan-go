#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E14：把「攻」从落点计数改成收益计量 —— 紧气之后到底换到了什么。

E13 的教训：`attack`（紧气攻率）组间分得开，但加藤正夫本人是 −0.60σ。
说明他的攻不是「多叫吃」，而是「叫吃之后有东西拿」。所以这里不看手数，看结果：

对每一手「攻击」（敌方某块从 气≥3 掉到 气≤2，且没被提掉）：
  kill     16 手内，这块（用事件时的代表子追踪）是否被提
  caps     16 手内，攻击方自己提掉对方多少子
  big      target 是 ≥5 子的大块
  follow   攻击方 4 手内是否在目标 3 路内再落子（持续施压）

每人聚合：
  atk       攻击手数
  kill      击杀率（kill / atk）
  big_kill  对大块的击杀率
  cap       每次攻击平均提子数
  follow    紧追率

用 p46 的 Geo 重放（同一套提子逻辑），不重复实现。
产物 _work/attack_payoff.json / _work/attack_games.jsonl
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "..", "_work")
sys.path.insert(0, HERE)
import sgfutil  # noqa: E402
from p46_thick import Geo, coords, N, NEI  # noqa: E402

MAX_GAMES = 25
MIN_PLIES = 800
MIN_GAMES = 6
W = 16          # 观察窗（手），黑白各 8 手
BIG = 5         # 大块阈值
FOLLOW_D = 3    # 「3 路内」的切比雪夫距离


def cheb(a, b):
    return max(abs(a % N - b % N), abs(a // N - b // N))


def analyse(seq):
    """返回 {color: 汇总 dict}。seq 是 [(color, point), ...]，color 1=黑 2=白。"""
    geo = Geo()
    st = {c: dict(plies=0, atk=0, kill=0, caps=0, capn=0, esc=0,
                  big_atk=0, big_kill=0, follow=0) for c in (1, 2)}
    # 事件：rep 代表子 / dl 到期 / c 攻击方 / big / killed / caps 总提子 /
    #       capn 目标 4 路内提子 / follow 紧追 / i0 发生手 / esc 对方脱困
    pending = []

    for i, (col, p) in enumerate(seq):
        # 1) 结算
        keep = []
        for ev in pending:
            if not ev["killed"] and geo.gid[ev["rep"]] < 0:
                ev["killed"] = 1
            if i >= ev["dl"]:
                if not ev["killed"]:
                    g = geo.gid[ev["rep"]]
                    if g >= 0 and len(geo.libs.get(g, ())) >= 5:
                        ev["esc"] = 1
                s = st[ev["c"]]
                s["kill"] += ev["killed"]
                s["caps"] += ev["caps"]
                s["capn"] += ev["capn"]
                s["esc"] += ev["esc"]
                s["follow"] += ev["follow"]
                if ev["big"]:
                    s["big_kill"] += ev["killed"]
            else:
                keep.append(ev)
        pending = keep

        # 2) 落子前敌块气数
        before = {}
        for q in NEI[p]:
            gq = geo.gid[q]
            if gq >= 0 and geo.color.get(gq) == 3 - col:
                before[gq] = len(geo.libs[gq])

        cap, atari, press, attack = geo.play(p, col)
        st[col]["plies"] += 1

        # 3) 紧追：攻击方 4 手内回到目标 3 路内
        for ev in pending:
            if (ev["c"] == col and not ev["follow"] and 0 < i - ev["i0"] <= 4
                    and cheb(p, ev["rep"]) <= FOLLOW_D):
                ev["follow"] = 1
        # 4) 提子记到同色未到期事件；目标 4 路内的单算一份
        if cap:
            for ev in pending:
                if ev["c"] != col:
                    continue
                ev["caps"] += cap
                for stn in geo.dead:
                    if cheb(stn, ev["rep"]) <= 4:
                        ev["capn"] += 1

        # 5) 新攻击
        for gq, b in before.items():
            if b < 3 or gq not in geo.sons:
                continue
            if len(geo.libs.get(gq, ())) > 2:
                continue
            rep = next(iter(geo.sons[gq]))
            big = len(geo.sons[gq]) >= BIG
            s = st[col]
            s["atk"] += 1
            if big:
                s["big_atk"] += 1
            pending.append(dict(rep=rep, dl=i + W, c=col, big=big, killed=0,
                                caps=0, capn=0, follow=0, i0=i, esc=0))

    # 收尾
    for ev in pending:
        s = st[ev["c"]]
        s["kill"] += ev["killed"]
        s["caps"] += ev["caps"]
        s["capn"] += ev["capn"]
        s["esc"] += ev["esc"]
        s["follow"] += ev["follow"]
        if ev["big"]:
            s["big_kill"] += ev["killed"]
    return st


def main():
    games = {}
    for line in open(os.path.join(WORK, "games_clean.jsonl"), encoding="utf-8"):
        g = json.loads(line)
        if g.get("moves"):
            games[g["id"]] = g
    mv = {}
    for line in open(os.path.join(WORK, "parsed.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        mv[r["id"]] = r["mv"]

    by_player = defaultdict(list)
    for gid in sorted(games):
        for nm in (games[gid].get("black"), games[gid].get("white")):
            if nm:
                by_player[nm].append(gid)
    pick = set()
    for nm, lst in by_player.items():
        if len(lst) < 20:
            continue
        step = max(1, len(lst) // MAX_GAMES)
        pick.update(lst[::step][:MAX_GAMES])
    print("抽样对局", len(pick), flush=True)

    rows = []
    acc = defaultdict(lambda: {"atk": 0, "kill": 0, "caps": 0, "capn": 0, "esc": 0,
                               "big_atk": 0, "big_kill": 0, "follow": 0,
                               "plies": 0, "games": 0})
    done = 0
    for gid in sorted(pick):
        raw = mv.get(gid)
        if not raw:
            continue
        seq = coords(raw)
        if len(seq) < 60:
            continue
        try:
            st = analyse(seq)
        except Exception as e:
            print("跳过", gid, type(e).__name__, e, flush=True)
            continue
        row = {"id": gid, "date": games[gid].get("date") or ""}
        for col, key in ((1, "b"), (2, "w")):
            nm = games[gid].get("black" if col == 1 else "white")
            s = st[col]
            if not nm or s["plies"] < 40:
                continue
            row[key] = {"atk": s["atk"], "kill": s["kill"], "caps": s["caps"],
                        "capn": s["capn"], "esc": s["esc"],
                        "big_atk": s["big_atk"], "big_kill": s["big_kill"],
                        "follow": s["follow"], "plies": s["plies"]}
            a = acc[nm]
            for k in ("atk", "kill", "caps", "capn", "esc", "big_atk",
                      "big_kill", "follow", "plies"):
                a[k] += s[k]
            a["games"] += 1
        rows.append(row)
        done += 1
        if done % 2000 == 0:
            print("已处理", done, flush=True)

    out = {}
    for nm, a in acc.items():
        if a["plies"] < MIN_PLIES or a["games"] < MIN_GAMES or a["atk"] < 40:
            continue
        out[nm] = {
            "games": a["games"], "plies": a["plies"], "atk": a["atk"],
            "atk_rate": round(100.0 * a["atk"] / a["plies"], 2),
            "kill": round(a["kill"] / a["atk"], 4),
            "cap": round(a["caps"] / a["atk"], 3),
            "capn": round(a["capn"] / a["atk"], 3),
            "esc": round(a["esc"] / a["atk"], 3),
            "big_atk": a["big_atk"],
            "big_kill": round(a["big_kill"] / a["big_atk"], 4) if a["big_atk"] >= 20 else None,
            "follow": round(a["follow"] / a["atk"], 4),
        }
    json.dump(out, open(os.path.join(WORK, "attack_payoff.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    with open(os.path.join(WORK, "attack_games.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("棋手", len(out), "局数", done)
    for nm in ("Kato Masao", "Otake Hideo", "Takemiya Masaki", "Cho Chikun",
               "Kobayashi Koichi", "Shi Yue", "Gu Li", "Lee Sedol", "Lee Changho",
               "Park Junghwan", "Shin Jinseo", "Ke Jie"):
        d = out.get(nm)
        if d:
            print(f"{nm:18s} atk={d['atk']:5d} kill={d['kill']:.3f} cap={d['cap']:.2f} "
                  f"big={d['big_kill']} capn={d['capn']:.2f} esc={d['esc']:.2f}")


if __name__ == "__main__":
    main()
