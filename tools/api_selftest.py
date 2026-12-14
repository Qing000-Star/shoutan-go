# -*- coding: utf-8 -*-
"""接口自检：对正在运行的手谈喂脏数据，只要出现 5xx 就算 bug。

200 带 error 是设计内的（前端据此提示），不算失败。

用法（先跑起 run.py）：
    python tools/api_selftest.py
    python tools/api_selftest.py http://127.0.0.1:8766
"""
import json
import os
import urllib.error
import urllib.request

import sys

B = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SHOUTAN_B", "http://127.0.0.1:8765")).rstrip("/")
bad = []


def call(path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(B + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()[:120]
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:120]
    except Exception as e:
        return "ERR", str(e)[:120]


CASES = [
    ("POST", "/api/ai", {"size": "abc", "moves": []}),
    ("POST", "/api/ai", {"size": 19, "moves": "Q16"}),
    ("POST", "/api/ai", {"moves": [None, 1, "Q16", ["A1"], {"x": 1}]}),
    ("POST", "/api/ai", {"moves": ["Q16"] * 2000, "visits": -5}),
    ("POST", "/api/ai", {"komi": "NaN", "moves": []}),
    ("POST", "/api/ai", {"visits": "abc", "moves": []}),
    ("POST", "/api/predict", {"player": ["a"], "moves": []}),
    ("POST", "/api/predict", {"player": "Ke Jie", "moves": [None, "zz", 3], "top": -3}),
    ("POST", "/api/predict", {"player": "Ke Jie", "moves": [], "lam": "x", "tilt": None}),
    ("POST", "/api/predict", {"player": "Ke Jie", "moves": [], "size": 0}),
    ("POST", "/api/compare", {}),
    ("POST", "/api/compare", {"a": "Ke Jie", "b": ["x"], "moves": [None]}),
    ("POST", "/api/review", {"id": ["x"]}),
    ("POST", "/api/review", {"moves": [None, 1], "player": "Ke Jie"}),
    ("POST", "/api/postgame", {"moves": []}),
    ("POST", "/api/postgame", {"moves": [None, "Q16"], "visits": "x"}),
    ("POST", "/api/postgame", {"id": 123}),
    ("POST", "/api/nope", {}),
    ("GET", "/api/games", None),
    ("GET", "/api/games?player=%00&limit=abc", None),
    ("GET", "/api/moves?id=../../etc/passwd", None),
    ("GET", "/api/moves?id=" + "9" * 500, None),
    ("GET", "/api/library?x=1", None),
    ("GET", "/../app/server.py", None),
    ("GET", "/api/", None),
    ("POST", "/api/ai", None, b"{not json"),
    ("POST", "/api/ai", None, b"\x00\x01\x02"),
]


def main():
    for c in CASES:
        method, path, body = c[0], c[1], c[2]
        raw = c[3] if len(c) > 3 else None
        st, txt = call(path, body, raw)
        flag = "BAD " if (isinstance(st, str) or st >= 500) else "ok  "
        if flag == "BAD ":
            bad.append((method, path, st, txt))
        print(f"{flag}{method:4s} {path[:42]:44s} {st} {txt[:70]!r}")

    print("=" * 60)
    if bad:
        print(f"失败：{len(bad)} 条出现 5xx 或连不上")
        raise SystemExit(1)
    print("通过：没有 5xx，脏输入全部被挡在 200 带 error 或 4xx")


if __name__ == "__main__":
    main()
