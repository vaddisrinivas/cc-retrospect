"""Localhost-only report server: serves the report, applies and undoes changes."""
from __future__ import annotations

import hmac
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from .render import DEFAULT_UI, UIS, render

HEADER = "X-Retrospect-Token"
PLACEHOLDER = "{{TOKEN}}"
MAX_BODY = 64 * 1024
_LOCAL = {"127.0.0.1", "localhost"}
_DONE = {"apply": "applied", "undo": "reverted"}
_STATUSES = {"applied", "reverted", "failed", "manual", "conflict"}
_ALIAS = {"already-applied": "applied", "nothing-to-undo": "reverted", "error": "failed"}


def _host_ok(value: str | None) -> bool:
    if not value:
        return True
    host = urlsplit(value if "//" in value else "//" + value).hostname
    return host in _LOCAL


def serve(
    report_dir: Path,
    *,
    apply_fn: Callable[[str], dict],
    undo_fn: Callable[[str], dict],
    magic_fn: Callable[[dict], dict] | None = None,
    undo_all_fn: Callable[[], list] | None = None,
    port: int = 0,
    ui: str = DEFAULT_UI,
    open_browser: bool = False,
):
    """Start the server in a thread. Returns (server, url, token). Stop: server.shutdown(); server.server_close()."""
    report_dir = Path(report_dir)
    token = secrets.token_urlsafe(24)
    lock = threading.Lock()
    undoable: dict[str, bool] = {}  # ids applied this run with a verified backup
    state = {"report": json.loads((report_dir / "report.json").read_text(encoding="utf-8"))}
    fns = {"apply": apply_fn, "undo": undo_fn}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # silent; per-change lines go through _log
            pass

        def _log(self, kind: str, cid: str, status: str) -> None:
            print(f"retrospect-serve {kind} id={cid} status={status}", file=sys.stderr, flush=True)

        def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            self._send(code, json.dumps(obj).encode("utf-8"))

        def _local(self) -> bool:
            return _host_ok(self.headers.get("Host")) and _host_ok(self.headers.get("Origin"))

        def do_GET(self):
            if not self._local():
                return self._json(403, {"error": "forbidden"})
            path = urlsplit(self.path).path
            page = "index.html" if path in ("/", "/index.html") else "wrapped.html" if path == "/wrapped.html" else None
            if page is None and path.startswith("/ui-") and path.endswith(".html") and path[4:-5] in UIS:
                page = path[1:]
            if page:
                html = (report_dir / page).read_text(encoding="utf-8").replace(PLACEHOLDER, token, 1)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/report.json":
                with lock:
                    return self._json(200, state["report"])
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._local():
                return self._json(403, {"error": "forbidden"})
            if not hmac.compare_digest(self.headers.get(HEADER, ""), token):
                return self._json(403, {"error": "bad token"})
            path = urlsplit(self.path).path
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    return self._json(413, {"error": "too large"})
                body = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, json.JSONDecodeError):
                return self._json(400, {"error": "bad json"})
            if path in ("/api/apply", "/api/undo"):
                return self._change(path.rsplit("/", 1)[1], body)
            if path == "/api/undo-all":
                return self._undo_all()
            if path == "/api/magic" and magic_fn:
                try:
                    return self._json(200, magic_fn(body))
                except Exception:
                    return self._json(500, {"ok": False, "error": "failed"})
            self._json(404, {"error": "not found"})

        def _record(self, kind: str, cid: str, r: Any) -> dict:
            """Normalise one apply/undo result to {id,ok,status,reason[,blocking]} and log it."""
            if not isinstance(r, dict):
                r = {"ok": bool(r)}
            ok = bool(r.get("ok", True))
            st = _ALIAS.get(str(r.get("status")), str(r.get("status")))
            if st not in _STATUSES:
                st = _DONE[kind] if ok else "failed"
            reason = r.get("message") or r.get("error") or ""
            out = {"id": cid, "ok": ok, "status": st, "reason": str(reason)[:500]}
            if kind == "apply":
                undoable[cid] = st == "applied" and bool(r.get("backup"))
            if r.get("blocking"):
                out["blocking"] = [str(b) for b in r["blocking"]]
            self._log(kind, cid, st)
            return out

        def _finish(self, results: list) -> None:
            by = {c["id"]: c for c in state["report"].get("changes", [])}
            for r in results:
                c = by.get(r["id"])
                if c is not None:
                    c["status"] = r["status"]
                    c["reason"] = r["reason"]
                    c["undoable"] = r["status"] == "applied" and undoable.get(r["id"], bool(c.get("undoable")))
            render(state["report"], report_dir, ui)
            code = 409 if any(r["status"] == "conflict" for r in results) else 200
            self._json(code, {"results": results, "report": state["report"]})

        def _change(self, kind: str, body: dict) -> None:
            ids = body.get("ids") if isinstance(body.get("ids"), list) else [body.get("id")]
            with lock:
                known = {c["id"]: c for c in state["report"].get("changes", [])}
                if not ids or any(not isinstance(i, str) or i not in known for i in ids):
                    return self._json(400, {"error": "unknown id"})
                results = []
                for cid in (str(i) for i in ids):
                    try:
                        results.append(self._record(kind, cid, fns[kind](cid)))
                    except Exception:
                        results.append(self._record(kind, cid, {"ok": False, "status": "failed", "message": "internal error"}))
                self._finish(results)

        def _undo_all(self) -> None:
            with lock:
                try:
                    if undo_all_fn:
                        rs = undo_all_fn()
                    else:
                        applied = [c["id"] for c in state["report"].get("changes", []) if c.get("status") == "applied" and c.get("undoable")]
                        rs = []
                        for cid in reversed(applied):
                            rs.append(dict(fns["undo"](cid), id=cid))
                            if not rs[-1].get("ok", True):
                                break
                except Exception:
                    rs = [{"id": "*", "ok": False, "status": "failed", "message": "internal error"}]
                self._finish([self._record("undo", str(r.get("id", "*")), r) for r in rs])

    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as e:
        if not port:
            raise
        # usually an older report still running on the fixed port: keep going on a free one
        print(f"port {port} unavailable ({e.strerror}); using a free port instead", file=sys.stderr)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if open_browser:
        webbrowser.open(url)
    return server, url, token
