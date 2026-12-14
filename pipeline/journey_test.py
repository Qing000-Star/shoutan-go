"""端到端走一遍用户路径：开局 → AI 落子 → 预测 → 复盘 → 换人对比 → 引擎复盘 → 深链反查。

和 smoke_test.py 的分工：smoke 起临时服务逐个打接口；这个脚本假设服务已在跑，
按用户实际走的顺序串起来，任一环节字段不对就退出码非零。

    python pipeline/journey_test.py                 # 默认 http://127.0.0.1:8765
    python pipeline/journey_test.py http://host:port
"""
import json, sys, time, urllib.request, urllib.parse

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
ok, fail = 0, 0


def call(path, body=None, timeout=180):
    url = BASE + path
    if body is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode("utf-8"))
    return d, time.time() - t0


def step(name, fn):
    global ok, fail
    try:
        msg = fn()
        ok += 1
        print("  [PASS] %-14s %s" % (name, msg))
    except Exception as e:
        fail += 1
        print("  [FAIL] %-14s %s: %s" % (name, type(e).__name__, e))


moves = []


def s1():
    d, dt = call("/api/health")
    assert d["ok"] and d["engine"], d
    return "引擎 %s，棋手 %d" % (d["engine"], d["players"])


def s2():
    global moves
    d, dt = call("/api/ai", {"moves": [], "visits": 40})
    assert d.get("move"), d
    moves = [[d["color"], d["move"]]]
    return "AI 执%s 下 %s（%.2fs）" % (d["color"], d["move"], dt)


def s3():
    global moves
    d, dt = call("/api/ai", {"moves": moves, "visits": 40})
    moves.append([d["color"], d["move"]])
    return "AI 回 %s（%.2fs）" % (d["move"], dt)


def s4():
    d, dt = call("/api/predict", {"moves": moves, "player": "Ke Jie", "top": 6})
    assert "error" not in d, d.get("error")
    assert len(d["candidates"]) == 6, len(d["candidates"])
    return "柯洁首选 %s p=%.3f（%.2fs）" % (d["candidates"][0]["move"],
                                            d["candidates"][0]["p"], dt)


game = {}


def s5():
    q = urllib.parse.quote("Ke Jie")
    d, dt = call("/api/games?player=%s&limit=3" % q)
    assert d["games"], d
    game.update(d["games"][0])
    return "%s %s 手 %s" % (game["id"], game["moves"], game["date"])


def s6():
    d, dt = call("/api/review", {"id": game["id"], "player": "Ke Jie"})
    assert "error" not in d, d.get("error")
    sm = d["summary"]
    assert 0 <= sm["hit1"] <= 1, sm
    assert len(d["moves"]) == game["moves"], (len(d["moves"]), game["moves"])
    return "命中 %.1f%% 名次 %.2f（%.2fs，%d 手）" % (sm["hit1"] * 100, sm["mean_rank"],
                                                  dt, len(d["moves"]))


def s7():
    mv = game_moves[:6]
    d, dt = call("/api/compare", {"moves": mv, "players": ["Ke Jie", "Park Junghwan"], "top": 3})
    items = d.get("items") or []
    assert len(items) == 2, items
    assert all(len(x["candidates"]) == 3 for x in items), [len(x["candidates"]) for x in items]
    return "两人各 3 手，同手首选 %s / %s（%.2fs）" % (
        items[0]["candidates"][0]["move"], items[1]["candidates"][0]["move"], dt)


def s8():
    d, dt = call("/api/postgame", {"id": game["id"], "visits": 4}, timeout=300)
    assert "error" not in d, d.get("error")
    assert len(d["curve"]) == d["plies"] + 1, (len(d["curve"]), d["plies"])
    return "%d 手，%.1fs，均失分 B%.2f/W%.2f" % (d["plies"], dt, d["avg"]["B"], d["avg"]["W"])


def s9():
    d, dt = call("/api/game?id=" + game["id"])
    assert d["komi"] == game["komi"], (d["komi"], game["komi"])
    return "反查 ok，贴目 %s" % d["komi"]


game_moves = []
print("走一遍用户路径：")
step("健康检查", s1)
step("AI 开局", s2)
step("AI 应手", s3)
step("风格预测", s4)
step("选一局", s5)
step("逐手复盘", lambda: s6())
game_moves = [[m["color"], m["move"]] for m in call("/api/review", {"id": game["id"]})[0]["moves"][:10]] if game else []
step("换人对比", s7)
step("引擎复盘", s8)
step("深链反查", s9)
print("\n%d 通过，%d 失败" % (ok, fail))
sys.exit(0 if fail == 0 else 1)
