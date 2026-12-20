"""本地 PostgREST 模拟服务：仅用于验证 CloudBaseStore 的请求格式与 CRUD 链路。

它不是真数据库，而是一个内存表 + 极简 PostgREST 语法解析器，覆盖 app.py 用到的
查询/插入/删除操作。跑法：

    python server/mock_pgrest.py            # 监听 127.0.0.1:8791
    set DB_BACKEND=cloudbase
    set CLOUDBASE_ENV_ID=flamingsky-d2gtib94a51d22307
    set CLOUDBASE_API_KEY=testkey
    set CLOUDBASE_BASE_URL=http://127.0.0.1:8791/v1/rdb/rest
    python -m uvicorn server.app:app --host 127.0.0.1 --port 8001
    FLAME_TEST_BASE=http://127.0.0.1:8001 python server/e2e_test.py
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

TABLES = {"users": {}, "sessions": {}, "tournaments": {}, "entries": {}}
SEQ = {"entries": 0}
LOCK = threading.Lock()
LAST_REQ = []


def _match(row, filters):
    for col, (op, val) in filters.items():
        actual = row.get(col)
        if op == "eq" and str(actual) != val:
            return False
        if op == "gt" and not (actual is not None and float(actual) > float(val)):
            return False
        if op == "gte" and not (actual is not None and float(actual) >= float(val)):
            return False
        if op == "lt" and not (actual is not None and float(actual) < float(val)):
            return False
    return True


def _parse_filters(qs):
    filters = {}
    for key, vals in qs.items():
        if key in ("select", "order", "limit", "prefer"):
            continue
        raw = vals[0]
        m = re.match(r"^(eq|neq|gt|gte|lt|lte|is)\.(.*)$", raw)
        if m:
            filters[key] = (m.group(1), m.group(2))
        else:
            filters[key] = ("eq", raw)
    return filters


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _table(self, path):
        m = re.match(r"^/v1/rdb/rest/([a-zA-Z_]+)$", path)
        return m.group(1) if m else None

    def do_GET(self):
        u = urlparse(self.path)
        table = self._table(u.path)
        qs = parse_qs(u.query, keep_blank_values=True)
        LAST_REQ.append(("GET", self.path, self.headers.get("Authorization")))
        if table not in TABLES:
            return self._send(404, {"message": "table not found"})
        sel = qs.get("select", ["*"])[0]
        filters = _parse_filters(qs)
        with LOCK:
            rows = [r for r in TABLES[table].values() if _match(r, filters)]
        if sel != "*":
            cols = [c.strip() for c in sel.split(",")]
            rows = [{c: r.get(c) for c in cols} for r in rows]
        order = qs.get("order", [None])[0]
        if order:
            col, _, direction = order.partition(".")
            rows.sort(key=lambda r: r.get(col, 0), reverse=(direction == "desc"))
        limit = qs.get("limit", [None])[0]
        if limit:
            rows = rows[:int(limit)]
        self._send(200, rows)

    def do_POST(self):
        u = urlparse(self.path)
        table = self._table(u.path)
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        body = json.loads(raw) if raw else None
        LAST_REQ.append(("POST", self.path, self.headers.get("Authorization")))
        if table not in TABLES:
            return self._send(404, {"message": "table not found"})
        with LOCK:
            items = body if isinstance(body, list) else [body]
            for item in items:
                if "id" not in item and table == "entries":
                    SEQ["entries"] += 1
                    item["id"] = SEQ["entries"]
                key = str(item.get("id") or item.get("token") or len(TABLES[table]))
                TABLES[table][key] = item
        self._send(201, [])

    def do_DELETE(self):
        u = urlparse(self.path)
        table = self._table(u.path)
        qs = parse_qs(u.query, keep_blank_values=True)
        LAST_REQ.append(("DELETE", self.path, self.headers.get("Authorization")))
        if table not in TABLES:
            return self._send(404, {"message": "table not found"})
        filters = _parse_filters(qs)
        with LOCK:
            for k in list(TABLES[table].keys()):
                if _match(TABLES[table][k], filters):
                    del TABLES[table][k]
        self._send(204, [])


def seed():
    now = 1700000000.0
    TABLES["tournaments"]["demo-spring"] = {
        "id": "demo-spring", "name": "春季花飞公开赛", "track_id": "", "track_name": "任意赛道",
        "laps": 3, "status": "ongoing", "start_at": now - 86400,
        "end_at": now + 7 * 86400, "description": "演示",
    }
    TABLES["tournaments"]["demo-timing"] = {
        "id": "demo-timing", "name": "计时挑战赛", "track_id": "", "track_name": "任意赛道",
        "laps": 1, "status": "upcoming", "start_at": now + 3 * 86400,
        "end_at": now + 10 * 86400, "description": "演示",
    }


if __name__ == "__main__":
    seed()
    srv = ThreadingHTTPServer(("127.0.0.1", 8791), Handler)
    print("mock PostgREST on http://127.0.0.1:8791/v1/rdb/rest", flush=True)
    srv.serve_forever()
