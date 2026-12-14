"""边界输入回归：只允许 200（合法结果）或 400/404（结构化中文错误），不允许 5xx / HTML / 空响应。"""
import json, sys, urllib.request, urllib.error

BASE = "http://127.0.0.1:8765"
CASES = [
    ("POST", "/api/ai", {"moves": [], "size": 19, "komi": 7.5, "visits": 8}),
    ("POST", "/api/ai", {"moves": [], "size": 9}),                       # 非 19 路
    ("POST", "/api/ai", {"moves": [["B", "ZZ99"]], "size": 19, "visits": 4}),  # 非法坐标
    ("POST", "/api/ai", {"moves": [], "size": 19, "visits": -5}),
    ("POST", "/api/ai", {"moves": [], "size": 19, "visits": 999999}),
    ("POST", "/api/ai", {"moves": [], "size": 19, "komi": "abc"}),
    ("POST", "/api/ai", {"moves": "", "size": 19}),
    ("POST", "/api/predict", {"moves": [], "player": "不存在的棋手", "top": 3}),
    ("POST", "/api/predict", {"moves": [], "player": "Ke Jie", "top": 0}),
    ("POST", "/api/predict", {"moves": [], "player": "Ke Jie", "top": 999}),
    ("POST", "/api/predict", {"moves": [], "player": "Ke Jie", "lam": -1}),
    ("POST", "/api/predict", {"moves": [], "player": "Ke Jie", "lam": "x"}),
    ("POST", "/api/predict", {"moves": [["B", "Q16"], ["B", "Q16"]], "player": "Ke Jie"}),
    ("POST", "/api/predict", {"moves": [], "size": 0}),
    ("POST", "/api/predict", {"moves": [], "size": "19"}),
    ("POST", "/api/compare", {"moves": [], "players": []}),
    ("POST", "/api/compare", {"moves": [], "players": "Ke Jie"}),
    ("POST", "/api/compare", {"moves": [], "players": ["Ke Jie", "不存在"]}),
    ("POST", "/api/review", {"id": "不存在", "player": "Ke Jie"}),
    ("POST", "/api/review", {"id": "", "player": "Ke Jie"}),
    ("POST", "/api/review", {"moves": [], "player": "Ke Jie", "top": -1}),
    ("POST", "/api/review", {"moves": [["X", "A1"]], "player": "Ke Jie"}),
    ("POST", "/api/postgame", {"id": "4x9z", "visits": 2}),
    ("POST", "/api/postgame", {"id": "不存在", "visits": 1}),
    ("POST", "/api/postgame", {"moves": [], "visits": 0}),
    ("POST", "/api/postgame", {"id": "4x9z", "visits": "many"}),
    ("POST", "/api/analytics", {"moves": []}),
    ("GET", "/api/games?player=", None),
    ("GET", "/api/games?player=%E4%B8%8D%E5%AD%98%E5%9C%A8", None),
    ("GET", "/api/games?limit=99999", None),
    ("GET", "/api/games?limit=abc", None),
    ("GET", "/api/game?id=", None),
    ("GET", "/api/game?id=..%2F..%2Fserver.py", None),
    ("GET", "/api/health", None),
    ("GET", "/api/library", None),
    ("GET", "/api/players", None),
    ("GET", "/nope.html", None),
    ("GET", "/analysis_logs/gtp_0.log", None),
]

bad = []
for method, path, body in CASES:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            code, raw, ctype = r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        code, raw, ctype = e.code, e.read(), e.headers.get("Content-Type", "")
    except Exception as e:
        bad.append((method, path, str(body)[:40], "EXC", repr(e)[:80])); continue
    ok = code in (200, 400, 404, 413)
    json_expected = path.startswith("/api/")
    parsed = None
    if json_expected:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            ok = False
    if code >= 500 or not ok or (json_expected and parsed is None):
        detail = json.dumps(parsed, ensure_ascii=False)[:120] if parsed is not None else (raw.decode("utf-8", "replace")[:120] if raw else "EMPTY")
        bad.append((method, path, str(body)[:40], code, detail))
    elif isinstance(parsed, dict) and parsed.get("error") and not str(parsed["error"]).strip():
        bad.append((method, path, str(body)[:40], code, "empty error text"))

print("cases=%d  bad=%d" % (len(CASES), len(bad)))
for b in bad:
    print("  ✗", b)
sys.exit(0 if not bad else 1)
