#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""端到端验收：起一个临时服务，逐项打接口，最后关掉。

    python pipeline/smoke_test.py              # 用 8900 起的临时端口
    python pipeline/smoke_test.py --port 8931
    python pipeline/smoke_test.py --url http://127.0.0.1:8765   # 打已在跑的服务

退出码 0 = 全过。
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def post(base, path, body, timeout=180):
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def get(base, path, timeout=60):
    with urllib.request.urlopen(base + path, timeout=timeout) as r:
        raw = r.read()
        return r.status, raw


def free_port(preferred=8900, tries=30):
    for p in range(preferred, preferred + tries):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise SystemExit("没有空闲端口")


def wait(base, timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            st, raw = get(base, "/api/library", timeout=3)
            if st == 200:
                return True
        except Exception:
            time.sleep(0.4)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--url", default="")
    a = ap.parse_args()

    proc = None
    if a.url:
        base = a.url.rstrip("/")
    else:
        port = a.port or free_port()
        base = f"http://127.0.0.1:{port}"
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        proc = subprocess.Popen(
            [PY, os.path.join(ROOT, "app", "server.py"), "--port", str(port)],
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if not wait(base):
            out = b""
            if proc.poll() is not None:
                out = proc.stdout.read()
            print("服务没起来：\n" + out.decode("utf-8", "replace")[-2000:])
            return 1

    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append((True, name, detail))
        except Exception as e:
            results.append((False, name, f"{type(e).__name__}: {e}"))

    # 1 静态页
    def pages():
        for p in ("/index.html", "/review.html", "/players.html", "/app.css", "/board.js"):
            st, _ = get(base, p)
            assert st == 200, p
        return "5 个静态资源 200"
    check("静态页", pages)

    # 2 棋手库
    def library():
        st, raw = get(base, "/api/library")
        d = json.loads(raw)
        assert d["n"] > 800, d["n"]
        top = d["items"][0]
        return f"{d['n']} 位，首位 {top['name']}"
    check("棋手库", library)

    # 2b 中文名反查对局（曾被静默返回 n=0）
    def cn_games():
        import urllib.parse
        st, raw = get(base, "/api/games?limit=3&player=" + urllib.parse.quote("申真谞"))
        d = json.loads(raw)
        assert d["n"] > 0, d
        assert d["player"] != "申真谞", d["player"]
        return f"申真谞 → {d['player']}（{d['n']} 局）"
    check("中文名反查", cn_games)

    # 2c 只有编号的深链（古谱：贴目 0 是合法值，不能被兜底成 7.5）
    def deep_link():
        st, raw = get(base, "/api/game?id=10zh")
        d = json.loads(raw)
        assert d.get("player"), d
        assert d.get("komi") == 0.0, d
        assert d.get("moves") == 254, d
        return f"{d['player']} vs {d['white']}，{d['moves']} 手，贴目 {d['komi']}"
    check("深链反查", deep_link)

    def komi_zero():
        st, d = post(base, "/api/review", {"id": "10zh", "top": 1})
        assert "error" not in d, d.get("error")
        assert d.get("komi") == 0.0, d.get("komi")
        assert len(d.get("moves") or []) == 254, len(d.get("moves") or [])
        return f"komi={d['komi']}，{len(d['moves'])} 手"
    check("古谱贴目", komi_zero)

    # 3 风格预测
    def predict():
        st, d = post(base, "/api/predict",
                     {"moves": [], "player": "Lee Sedol", "top": 3})
        assert "error" not in d, d.get("error")
        c = d["candidates"]
        assert len(c) == 3
        return f"首选 {c[0]['move']} p={c[0]['p']:.3f}"
    check("风格预测", predict)

    # 4 AI 落子
    def ai():
        st, d = post(base, "/api/ai", {"moves": [["B", "Q16"]], "visits": 60})
        assert d.get("move"), d
        return f"回 {d['move']}（{d['color']}）"
    check("AI 落子", ai)

    # 5 复盘：逐手政策
    def review():
        st, d = post(base, "/api/review", {"id": "301i", "player": "Lee Sedol"})
        assert "error" not in d, d.get("error")
        return f"{len(d['moves'])} 手，命中 {d['summary']['player_hit1']*100:.1f}%"
    check("逐手复盘", review)

    # 6 引擎胜率（只跑前 24 手，省时间）
    def postgame():
        st, d = post(base, "/api/review", {"id": "301i", "player": "Lee Sedol"})
        mv = [m["move"] for m in d["moves"][:24]]
        st, d = post(base, "/api/postgame", {"moves": mv, "komi": 6.5, "visits": 24})
        assert "error" not in d, d.get("error")
        return f"{d['plies']} 手曲线，最大失分 {max(b['loss'] for b in d['blunders']) if d['blunders'] else 0} 点"
    check("引擎胜率", postgame)

    # 7 同局面对比
    def compare():
        st, d = post(base, "/api/compare",
                     {"moves": [["B", "Q16"], ["W", "D4"]],
                      "players": ["Park Jungwhan", "Ke Jie"]})
        assert "error" not in d, d.get("error")
        return " / ".join(i["player"] + "→" + (i.get("candidates") or [{}])[0].get("move", "?")
                          for i in d["items"] if "error" not in i)
    check("同局面对比", compare)

    # 8 可复盘对局列表
    def games():
        st, raw = get(base, "/api/games?player=Lee%20Sedol&limit=3")
        d = json.loads(raw)
        assert d["n"] > 0
        return f"{d['n']} 局，首局 {d['games'][0]['id']}（{d['games'][0]['moves']} 手）"
    check("对局列表", games)

    # 9 桌面端外壳
    def desk():
        st, raw = get(base, "/desktop")
        assert st == 200 and len(raw) > 3000, st
        for p in ("/desktop.css", "/desktop.js"):
            st, _ = get(base, p)
            assert st == 200, p
        return "外壳 + 样式 + 逻辑 200"
    check("桌面端", desk)

    # 10 整盘着手（前端回放用）
    def moves():
        st, raw = get(base, "/api/moves?id=301i")
        d = json.loads(raw)
        assert "error" not in d, d.get("error")
        assert d["n"] > 100 and d["moves"][0][1:].isdigit(), d["moves"][:2]
        return f"{d['n']} 手，首手 {d['moves'][0]}"
    check("整盘着手", moves)

    # 11 棋形轴（E13）
    def thick():
        st, raw = get(base, "/api/library")
        d = json.loads(raw)
        hit = [x for x in d["items"] if x.get("thick")]
        assert len(hit) > 500, len(hit)
        ot = [x for x in hit if x["name"] == "Otake Hideo"]
        assert ot and ot[0]["thick"]["thick_pct"] > 90, ot[:1]
        return f"{len(hit)} 位有棋形数据，大竹厚味 {ot[0]['thick']['thick_pct']:.0f}"
    check("棋形轴", thick)

    # 12 攻击收益（E14）
    def payoff():
        st, raw = get(base, "/api/library")
        d = json.loads(raw)
        hit = [x for x in d["items"] if x.get("atk") and x["atk"].get("pct") is not None]
        assert len(hit) > 500, len(hit)
        kt = [x for x in hit if x["name"] == "Kato Masao"]
        assert kt and kt[0]["atk"]["pct"] > 70, kt[:1]
        return f"{len(hit)} 位有攻击收益，加藤 {kt[0]['atk']['pct']:.0f}"
    check("攻击收益", payoff)

    # 13 布局口味（E16）
    def layout():
        st, raw = get(base, "/api/library")
        d = json.loads(raw)
        hit = [x for x in d["items"] if x.get("layout") and x["layout"].get("corner")]
        assert len(hit) > 500, len(hit)
        tm = [x for x in hit if x["name"] == "Takemiya Masaki"]
        ot = [x for x in hit if x["name"] == "Otake Hideo"]
        assert tm and tm[0]["layout"]["star"] > 0.35, tm[:1]
        assert ot and ot[0]["layout"]["komoku"] > 0.28, ot[:1]
        return f"{len(hit)} 位有布局数据，武宫星 {tm[0]['layout']['star']*100:.0f}%"
    check("布局口味", layout)

    # 14 布局结构（E17）
    def struct():
        st, raw = get(base, "/api/library")
        d = json.loads(raw)
        hit = [x for x in d["items"] if x.get("struct") and x["struct"].get("corners")]
        assert len(hit) > 500, len(hit)
        sj = [x for x in hit if x["name"] == "Shin Jinseo"]
        ot = [x for x in hit if x["name"] == "Otake Hideo"]
        assert sj and sj[0]["struct"]["sansan"] > 0.12, sj[:1]
        assert ot and ot[0]["struct"]["sansan"] < 0.03, ot[:1]
        return f"{len(hit)} 位有布局结构，申真谞点三三 {sj[0]['struct']['sansan']*100:.0f}%"
    check("布局结构", struct)

    if proc is not None:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    print("端到端验收 · " + base)
    print("=" * 62)
    bad = 0
    for ok, name, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name:<10} {detail}")
        bad += 0 if ok else 1
    print("=" * 62)
    print(f"  {len(results) - bad}/{len(results)} 通过")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
