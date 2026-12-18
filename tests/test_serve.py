"""Server tests: loopback bind, token gate, injected apply/undo round trip."""
import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from cc_retrospect.report import render, serve

FIX = Path(__file__).parent / "fixtures" / "report_synth.json"


@pytest.fixture()
def srv(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    report = json.loads(FIX.read_text(encoding="utf-8"))
    out = tmp_path / "out"
    render(report, out)
    calls = []

    def ok(kind):
        def f(cid):
            calls.append((kind, cid))
            return {"ok": True}
        return f

    server, url, token = serve(out, apply_fn=ok("apply"), undo_fn=ok("undo"))
    yield server, url, token, calls, out, report
    server.shutdown()
    server.server_close()


def req(url, path, body=None, token=None, headers=None):
    h = dict(headers or {})
    if token is not None:
        h["X-Retrospect-Token"] = token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url.rstrip("/") + path, data=data, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_binds_loopback_only(srv):
    server, url, *_ = srv
    assert server.server_address[0] == "127.0.0.1"
    assert url.startswith("http://127.0.0.1:")


def test_index_has_token_injected_and_no_placeholder(srv):
    _, url, token, *_ = srv
    code, body = req(url, "/")
    html = body.decode()
    assert code == 200 and token in html and "{{TOKEN}}" not in html


@pytest.mark.parametrize("tok", [None, "wrong", ""])
def test_rejects_missing_or_wrong_token(srv, tok):
    _, url, _, calls, *_ = srv
    for p in ("/api/apply", "/api/undo"):
        code, _ = req(url, p, {"id": "c-polling"}, token=tok)
        assert code == 403
    assert calls == []


def test_rejects_foreign_host_header(srv):
    _, url, token, calls, *_ = srv
    code, _ = req(url, "/api/apply", {"id": "c-polling"}, token=token, headers={"Host": "evil.example"})
    assert code == 403 and calls == []


def test_report_json_get(srv):
    _, url, _, _, _, report = srv
    code, body = req(url, "/report.json")
    assert code == 200 and json.loads(body)["version"] == report["version"]


def test_apply_undo_round_trip(srv):
    _, url, token, calls, out, _ = srv
    code, body = req(url, "/api/apply", {"id": "c-polling"}, token=token)
    j = json.loads(body)
    assert code == 200 and j["results"] == [{"id": "c-polling", "ok": True, "status": "applied", "reason": ""}]
    st = {c["id"]: c["status"] for c in j["report"]["changes"]}
    assert st["c-polling"] == "applied"
    assert json.loads((out / "report.json").read_text())["changes"][0]["status"] == "applied"
    code, body = req(url, "/api/undo", {"id": "c-polling"}, token=token)
    assert {c["id"]: c["status"] for c in json.loads(body)["report"]["changes"]}["c-polling"] == "reverted"
    assert calls == [("apply", "c-polling"), ("undo", "c-polling")]


def test_apply_many_ids(srv):
    _, url, token, calls, *_ = srv
    code, body = req(url, "/api/apply", {"ids": ["c-polling", "c-reads"]}, token=token)
    assert code == 200 and [r["ok"] for r in json.loads(body)["results"]] == [True, True]
    assert len(calls) == 2


def test_unknown_id_and_bad_json(srv):
    _, url, token, calls, *_ = srv
    assert req(url, "/api/apply", {"id": "nope"}, token=token)[0] == 400
    r = urllib.request.Request(url + "api/apply", data=b"{", headers={"X-Retrospect-Token": token})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(r, timeout=5)
    assert e.value.code == 400 and calls == []


def test_failing_fn_marks_failed_without_leaking(tmp_path):
    out = tmp_path / "o"
    render(json.loads(FIX.read_text()), out)

    def boom(cid):
        raise RuntimeError("secret internal path /x/y")

    server, url, token = serve(out, apply_fn=boom, undo_fn=boom)
    try:
        code, body = req(url, "/api/apply", {"id": "c-polling"}, token=token)
        j = json.loads(body)
        assert code == 200 and j["results"][0]["ok"] is False
        assert "secret" not in body.decode()
        assert {c["id"]: c["status"] for c in j["report"]["changes"]}["c-polling"] == "failed"
    finally:
        server.shutdown()
        server.server_close()


def test_magic_404_without_fn(srv):
    _, url, token, *_ = srv
    assert req(url, "/api/magic", {"prompt": "x"}, token=token)[0] == 404


def test_ui_pages_served_with_token_and_bad_names_404(srv):
    _, url, token, *_ = srv
    code, body = req(url, "/ui-editorial.html")
    assert code == 200 and token in body.decode() and "{{TOKEN}}" not in body.decode()
    for bad in ("/ui-evil.html", "/ui-../x", "/ui-.html"):
        assert req(url, bad)[0] == 404


def test_fixed_port_is_used_and_busy_port_falls_back(tmp_path, capsys):
    import socket
    out = tmp_path / "out"
    render(json.loads(FIX.read_text(encoding="utf-8")), out)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    noop = lambda cid: {"ok": True}  # noqa: E731
    a, url_a, _ = serve(out, apply_fn=noop, undo_fn=noop, port=free)
    try:
        assert url_a == f"http://127.0.0.1:{free}/"
        b, url_b, _ = serve(out, apply_fn=noop, undo_fn=noop, port=free)  # same port is now busy
        try:
            assert url_b != url_a and "unavailable" in capsys.readouterr().err
            assert req(url_b, "/")[0] == 200
        finally:
            b.shutdown()
            b.server_close()
    finally:
        a.shutdown()
        a.server_close()


def test_report_port_default_is_fixed():
    from cc_retrospect.config import Config
    assert Config().report.port == 8737
