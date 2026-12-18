"""Apply and undo catalogue changes with a verified backup taken before any mutation.

A change (see data/changes.json) has `targets`, `detect`, `apply` steps and optional `undo` steps.
Flow: detect -> backup targets (exists, byte-identical, sha256 recorded) -> run steps -> re-run detect.
Undo restores the backed-up bytes exactly (sha256 re-checked first). A failed step rolls back at once.
State: <data_dir>/apply_state.json. Backups: <data_dir>/backups/<ts>-<id>/{manifest.json,0,1,..}.
Steps run via `sh -c` with HOME, CODEX_HOME, CCR_DIR (package dir) and PY (interpreter) set; never sudo/osascript.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

CC_DIR = Path(__file__).resolve().parent
FORBIDDEN = re.compile(r"(^|[\s;&|(])(sudo|osascript)(\s|$)")
MANUAL_RC = 3  # a step exiting 3 means "needs a human"


def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _env() -> dict:
    h = str(home())
    e = dict(os.environ, HOME=h, CCR_DIR=str(CC_DIR), PY=sys.executable)
    e.setdefault("CODEX_HOME", h + "/.codex")
    return e


def _sh(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", cmd], env=_env(), capture_output=True, text=True, timeout=300)


def detect(change: dict) -> bool:
    """True when the change is already in effect (detect command exits 0)."""
    return _sh(change["detect"]).returncode == 0


def target_path(t: str) -> Path:
    e = _env()
    if t.startswith("~/"):
        return Path(e["HOME"]) / t[2:]
    return Path(t.replace("$CODEX_HOME", e["CODEX_HOME"]).replace("$CCR_DIR", e["CCR_DIR"]))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _atomic_write(p: Path, data: bytes | str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    if isinstance(data, str):
        data = data.encode()
    tmp.write_bytes(data)
    os.replace(tmp, p)


def _state_path(config) -> Path:
    return Path(config.data_dir) / "apply_state.json"


def _state(config) -> dict:
    p = _state_path(config)
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def _set_state(config, cid: str, status: str, backup: Path | None = None, **extra) -> None:
    s = _state(config)
    prev = s.get(cid, {}).get("backup")
    s[cid] = {"status": status, "backup": str(backup) if backup else prev, "at": time.strftime("%FT%T"), **extra}
    _atomic_write(_state_path(config), json.dumps(s, indent=1))


def _file_sha(p: Path) -> str:
    """sha256 of the file bytes, 'absent' if missing, 'link:<target>' for symlinks."""
    if p.is_symlink():
        return "link:" + os.readlink(p)
    return _sha(p) if p.is_file() else "absent"


def _post_shas(backup: Path) -> dict:
    files = json.loads((backup / "manifest.json").read_text())["files"]
    return {f["path"]: _file_sha(Path(f["path"])) for f in files}


def _tail(text: str, n: int = 500) -> str:
    return (text or "").strip()[-n:]


def info_of(config, cid: str) -> dict:
    """Public state record: status plus rc/reason when a step failed."""
    return dict(_state(config).get(cid, {}))


def status_of(config, cid: str) -> str:
    return _state(config).get(cid, {}).get("status", "proposed")


class BackupError(RuntimeError):
    pass


def _backup(config, cid: str, paths: list[Path]) -> Path:
    """Copy each path under the backup dir, verify bytes + sha256, write manifest. Raises BackupError."""
    b = Path(config.data_dir) / "backups" / (time.strftime("%Y%m%dT%H%M%S") + "-" + cid)
    n = 0
    while b.exists():  # two backups in one second
        n += 1
        b = b.with_name(b.name.split("+")[0] + f"+{n}")
    files = []
    for p in paths:
        if p.is_symlink():
            files.append({"path": str(p), "kind": "symlink", "link": os.readlink(p)})
        elif p.is_file():
            slot = str(len(files))
            dst = b / slot
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            src_sha = _sha(p)
            if not dst.is_file() or dst.stat().st_size != p.stat().st_size or _sha(dst) != src_sha:
                raise BackupError(f"backup verify failed for {p}")
            files.append({"path": str(p), "kind": "file", "slot": slot, "sha256": src_sha, "size": dst.stat().st_size})
        else:
            files.append({"path": str(p), "kind": "absent"})
    b.mkdir(parents=True, exist_ok=True)
    _atomic_write(b / "manifest.json", json.dumps({"id": cid, "files": files}, indent=1))
    if not (b / "manifest.json").stat().st_size:
        raise BackupError("backup manifest empty")
    return b


def _restore(backup: Path) -> None:
    """Put every recorded path back to its backed-up state. Verifies sha256 of the stored copy first."""
    files = json.loads((backup / "manifest.json").read_text())["files"]
    for f in files:  # verify all before touching anything
        if f["kind"] == "file" and _sha(backup / f["slot"]) != f["sha256"]:
            raise BackupError(f"backup corrupt for {f['path']}")
    for f in files:
        p = Path(f["path"])
        if f["kind"] == "file":
            tmp = p.with_name(p.name + ".undo")
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup / f["slot"], tmp)
            if p.is_symlink():
                p.unlink()
            os.replace(tmp, p)
        elif f["kind"] == "symlink":
            if p.is_symlink() or p.is_file():
                p.unlink()
            os.symlink(f["link"], p)
        elif p.is_symlink() or p.is_file():
            p.unlink()


def _result(cid: str, status: str, ok: bool, message: str = "", backup: Path | None = None) -> dict:
    return {"id": cid, "status": status, "ok": ok, "message": message, "backup": str(backup) if backup else None}


def _find(cid: str, changes: list[dict] | None) -> dict | None:
    if changes is None:
        from cc_retrospect.pipeline import load_changes  # lane A; lazy so apply works standalone
        changes = load_changes()
    return next((c for c in changes if c["id"] == cid), None)


def _mark_applied(config, cid: str, b: Path) -> None:
    seq = max([v.get("seq", 0) for v in _state(config).values()] + [0]) + 1
    _set_state(config, cid, "applied", b, seq=seq, post=_post_shas(b))


def apply_change(change_id: str, *, config, changes: list[dict] | None = None) -> dict:
    """Apply one change. Returns {id,status,ok,message,backup}. status: applied|already-applied|manual|failed|error."""
    c = _find(change_id, changes)
    if c is None:
        return _result(change_id, "error", False, f"unknown change id: {change_id}")
    steps = c.get("apply") or []
    if any(FORBIDDEN.search(s) for s in steps):
        return _result(change_id, "error", False, "refused: step uses sudo/osascript")
    if detect(c):
        _set_state(config, change_id, "applied")
        return _result(change_id, "already-applied", True)
    h = str(home()) + "/"
    paths = [p for p in (target_path(t) for t in c.get("targets", [])) if str(p).startswith(h)]
    for p in list(paths):  # a symlinked file is written through: back up what it points to as well
        real = p.resolve()
        if p.is_symlink() and real.is_file() and real not in paths:
            paths.append(real)
    try:
        b = _backup(config, change_id, paths)
    except (BackupError, OSError) as e:
        return _result(change_id, "error", False, f"no changes made, backup failed: {e}")
    for step in steps:
        r = _sh(step)
        if r.returncode:
            _restore(b)  # failed step leaves originals intact
            manual = r.returncode == MANUAL_RC
            why = _tail(r.stderr) or f"step exited {r.returncode}"
            _set_state(config, change_id, "manual" if manual else "failed", b, rc=r.returncode, reason=why)
            return _result(change_id, "manual" if manual else "failed", False, why, b)
    if not detect(c):
        _restore(b)
        why = "detect still false after apply; rolled back"
        _set_state(config, change_id, "failed", b, rc=0, reason=why)
        return _result(change_id, "failed", False, why, b)
    _mark_applied(config, change_id, b)
    return _result(change_id, "applied", True, "", b)


def set_env(path: Path, pairs: dict[str, str]) -> None:
    """Upsert KEY=VALUE lines in a dotenv file. Writes through a symlink (the link stays) and keeps the file mode."""
    real = Path(os.path.realpath(path))
    lines = real.read_text().splitlines(keepends=True) if real.is_file() else []
    out, seen = [], set()
    for ln in lines:
        key = ln.split("=", 1)[0].strip()
        if "=" in ln and not ln.lstrip().startswith("#") and key in pairs:
            if key not in seen:
                out.append(f"{key}={pairs[key]}\n")
                seen.add(key)
        else:
            out.append(ln if ln.endswith("\n") else ln + "\n")
    out += [f"{k}={v}\n" for k, v in pairs.items() if k not in seen]
    mode = real.stat().st_mode & 0o7777 if real.is_file() else None
    _atomic_write(real, "".join(out))
    if mode is not None:
        os.chmod(real, mode)


def _kv(args: list[str]) -> dict[str, str]:
    return dict(a.split("=", 1) for a in args)


def main(argv: list[str]) -> int:
    """`setenv K=V..` writes ~/.cc-retrospect/config.env; `guard-is key=value..` exits 0 when the effective guard setting matches."""
    cmd, pairs = (argv + [""])[0], _kv(argv[1:])
    if cmd == "setenv":
        set_env(home() / ".cc-retrospect" / "config.env", pairs)
        return 0
    if cmd == "guard-is":
        from cc_retrospect import guard
        from cc_retrospect.config import load_config
        eff = guard.settings(load_config())
        return 0 if all(str(eff.get(k)).lower() == v for k, v in pairs.items()) else 1
    print("usage: apply.py setenv K=V.. | guard-is key=value..", file=sys.stderr)
    return 2


def _blocking(config, cid: str, paths: set[str]) -> list[str]:
    st = _state(config)
    me = st.get(cid, {}).get("seq", 0)
    out = [(v.get("seq", 0), k) for k, v in st.items()
           if k != cid and v.get("status") == "applied" and v.get("seq", 0) > me and paths & set(v.get("post", {}))]
    return [k for _, k in sorted(out)]


def undo_change(change_id: str, *, config, changes: list[dict] | None = None) -> dict:
    """Restore the backup taken by the last apply of this id, then run the change's `undo` steps.

    Refuses with status "conflict" (and `blocking` ids) when a touched file no longer matches the
    sha256 recorded right after apply, i.e. a later change edited it. Undo those first (LIFO).
    """
    s = _state(config).get(change_id)
    if s is None and _find(change_id, changes) is None:  # typo guard: parity/schedule ids have state once applied
        return _result(change_id, "error", False, f"unknown change id: {change_id}")
    if not s or not s.get("backup") or s["status"] in ("reverted", "failed", "manual"):
        return _result(change_id, "nothing-to-undo", True)
    post = s.get("post") or {}
    drift = [p for p, h in post.items() if _file_sha(Path(p)) != h]
    if drift:
        r = _result(change_id, "conflict", False, "file changed since apply: " + ", ".join(Path(p).name for p in drift))
        r["blocking"] = _blocking(config, change_id, set(drift))
        return r
    b = Path(s["backup"])
    try:
        _restore(b)
    except (BackupError, OSError, ValueError) as e:
        return _result(change_id, "error", False, f"undo aborted, nothing restored: {e}", b)
    steps: list[str] = []
    try:
        c = _find(change_id, changes)
        steps = (c or {}).get("undo") or []
    except ImportError:
        pass
    for step in steps:
        if not FORBIDDEN.search(step):
            _sh(step)
    _set_state(config, change_id, "reverted", b)
    return _result(change_id, "reverted", True, "", b)


def undo_all(config, changes: list[dict] | None = None) -> list[dict]:
    """Undo every applied change, newest apply first (LIFO). Stops at the first non-ok result."""
    st = _state(config)
    order = sorted((k for k, v in st.items() if v.get("status") == "applied" and v.get("backup")), key=lambda k: st[k].get("seq", 0), reverse=True)
    out = []
    for cid in order:
        r = undo_change(cid, config=config, changes=changes)
        out.append(r)
        if not r["ok"]:
            break
    return out


def write_files(change_id: str, files: dict[Path, str], *, config) -> dict:
    """Write whole files through the same backup/undo path (used by parity and schedule).

    Backs up every path first (verified), then writes atomically. `undo_change(change_id)` restores them.
    """
    paths = [Path(p) for p in files]
    try:
        b = _backup(config, change_id, paths)
    except (BackupError, OSError) as e:
        return _result(change_id, "error", False, f"no changes made, backup failed: {e}")
    try:
        for p, text in files.items():
            _atomic_write(Path(p), text)
    except OSError as e:
        _restore(b)
        _set_state(config, change_id, "failed", b, reason=_tail(str(e)))
        return _result(change_id, "failed", False, str(e), b)
    _mark_applied(config, change_id, b)
    return _result(change_id, "applied", True, "", b)


def auto_apply_low_risk(config, changes: list[dict]) -> list[dict]:
    """Apply risk=low, non-manual, not-yet-applied, not-previously-failed changes. Off unless apply.auto_low_risk."""
    ap = getattr(config, "apply", None)
    if not getattr(ap, "auto_low_risk", False):
        return []
    out = []
    for c in changes:
        if c.get("risk") != "low" or status_of(config, c["id"]) in ("failed", "manual", "reverted"):
            continue
        if any("manual:" in s for s in c.get("apply") or []) or detect(c):
            continue
        out.append(apply_change(c["id"], config=config, changes=changes))
    return out


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
