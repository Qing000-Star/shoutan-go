#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""手谈 · 一键启动 / 自检

    python run.py            # 自检 → 起服务 → 打开浏览器
    python run.py --check    # 只自检，不动服务
    python run.py --port 9000 --no-browser

设计原则：缺件不崩、说清缺什么、能用的部分照常可用。
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

CHECKS = [
    # (相对路径, 说明, 缺了会怎样, 是否致命)
    ("app/server.py", "服务端", "整个程序无法启动", True),
    ("app/index.html", "对弈页", "打不开首页", True),
    ("_work/style_feats.json", "棋风特征表", "风格预测不可用（重跑 pipeline/s7_features.py）", False),
    ("_work/style_neighbors.json", "风格邻居/信度", "相似棋手与信度标签不显示", False),
    ("engine/katago.exe", "KataGo 引擎", "对弈/分析不可用，转入档案模式", False),
    ("engine/b18c384.bin.gz", "引擎权重", "同上", False),
    ("engine/default_gtp.cfg", "GTP 配置", "同上", False),
    ("engine/analysis_s1.cfg", "分析配置", "逐手复盘不可用", False),
    ("围棋棋谱档案/data/games.csv", "棋谱索引", "复盘室没有可下的棋", False),
]


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f}{u}" if u == "B" else f"{n:.1f}{u}"
        n /= 1024.0


def check():
    print("手谈 · 自检")
    print("=" * 58)
    bad = []
    fatal = False
    for rel, what, impact, must in CHECKS:
        p = os.path.join(ROOT, rel)
        ok = os.path.exists(p)
        size = human(os.path.getsize(p)) if ok else "—"
        mark = "OK " if ok else ("缺失" if must else "可选")
        print(f"  [{mark}] {what:<10} {rel:<28} {size:>8}")
        if not ok:
            bad.append((rel, impact, must))
            fatal = fatal or must
    print("-" * 58)
    if bad:
        for rel, impact, must in bad:
            print(f"  · 缺 {rel}：{impact}")
    else:
        print("  全部就绪。")
    # 端口提示
    return (not fatal), fatal


def free_port(preferred=8765, tries=20):
    for p in range(preferred, preferred + tries):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return preferred


def wait_ready(port, timeout=90.0):
    url = f"http://127.0.0.1:{port}/api/library"
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    json.loads(r.read().decode("utf-8"))
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--check", action="store_true", help="只自检")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    ok, fatal = check()
    if a.check:
        return 0 if ok else 1
    if fatal:
        print("\n关键文件缺失，先补齐再启动。")
        return 1

    port = free_port(a.port)
    if port != a.port:
        print(f"\n端口 {a.port} 被占用，改用 {port}。")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1")
    cmd = [PY, os.path.join(ROOT, "app", "server.py"), "--port", str(port)]
    print("\n启动：" + " ".join(cmd) + "\n")
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env)
    try:
        if wait_ready(port):
            url = f"http://127.0.0.1:{port}/index.html"
            print(f"就绪 → {url}")
            print("（Ctrl+C 停止）\n")
            if not a.no_browser:
                webbrowser.open(url)
        else:
            print("服务启动超时：看上面的输出，端口可能被占或引擎加载失败。")
        proc.wait()
    except KeyboardInterrupt:
        print("\n停止中…")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
