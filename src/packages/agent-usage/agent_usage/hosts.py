"""Durable per-host call ledgers and Rex snapshot exchange (no conversation content)."""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .records import TOKEN_FIELDS, merge_copies, record

ACCOUNT_FIELDS = ("limits", "plans", "reset_credits", "reset_credit_sources")


def publish(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        try:
            json.dump(data, file, allow_nan=False, separators=(",", ":"))
            file.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def local_id(directory: Path) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "host-id"
    try:
        with path.open("x") as file:
            file.write(str(uuid.uuid4()))
    except FileExistsError:
        pass
    return path.read_text().strip()


def snapshot(host_id: str, records: list, dashboard: dict) -> dict:
    return {"version": 1, "host_id": host_id, "label": socket.gethostname(),
            "captured_at": dashboard["generated_at"], "records": records,
            "account": {key: dashboard[key] for key in ACCOUNT_FIELDS}}


def validate(data: dict) -> dict:
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("unsupported snapshot version")
    if not isinstance(data.get("host_id"), str) or not data["host_id"]:
        raise ValueError("missing host identity")
    if type(data.get("captured_at")) is not int or not 0 < data["captured_at"] <= time.time() * 1000 + 300000:
        raise ValueError("invalid capture time")
    if not isinstance(data.get("records"), list):
        raise ValueError("invalid records")
    clean = []
    for item in data["records"]:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) for k in ("provider", "model", "session", "key")):
            raise ValueError("invalid record identity")
        if any(type(item.get(k)) is not int or item[k] < 0 for k in (*TOKEN_FIELDS, "ts")):
            raise ValueError("invalid token count or timestamp")
        cost = item.get("reported_cost")
        if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
            raise ValueError("invalid cost")
        clean.append(record(*(item[k] for k in ("provider", "model", "session", "ts", "key")),
                            **{k: item[k] for k in TOKEN_FIELDS}, reported_cost=cost, fast=item.get("fast") is True))
    account = data.get("account", {})
    if not isinstance(account, dict) or any(not isinstance(account.get(k), dict if k == "plans" else list) for k in ACCOUNT_FIELDS):
        raise ValueError("invalid account snapshot")
    def number(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    for window in account["limits"]:
        if (not isinstance(window, dict) or not all(isinstance(window.get(k), str) for k in ("provider", "name"))
                or not number(window.get("used_percent"))
                or any(window.get(k) is not None and not number(window[k]) for k in ("resets_at", "captured_at"))):
            raise ValueError("invalid limit window")
    for credit in account["reset_credits"]:
        if (not isinstance(credit, dict) or not all(isinstance(credit.get(k), str) for k in ("provider", "title"))
                or credit.get("expires_at") is not None and not number(credit["expires_at"])):
            raise ValueError("invalid reset credit")
    if not all(isinstance(v, str) for v in account["plans"].values()) or not all(isinstance(v, str) for v in account["reset_credit_sources"]):
        raise ValueError("invalid plan or credit source")
    return {"host_id": data["host_id"], "captured_at": data["captured_at"], "records": clean,
            "account": {k: account[k] for k in ACCOUNT_FIELDS}}


class Store:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory
        self.path = directory / "hosts.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS calls (host TEXT, key TEXT, payload TEXT, PRIMARY KEY(host,key));
                CREATE TABLE IF NOT EXISTS hosts (id TEXT PRIMARY KEY, label TEXT, captured_at INTEGER,
                    account TEXT, local INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, host TEXT, label TEXT,
                    status TEXT, last_success INTEGER, error TEXT);
            """)
        self.path.chmod(0o600)

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def records(self, host: str) -> list:
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM calls WHERE host=?", (host,))]

    def save_records(self, host: str, records: list) -> list:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = [json.loads(row[0]) for row in db.execute("SELECT payload FROM calls WHERE host=?", (host,))]
            merged = merge_copies(old + records)
            db.executemany("INSERT OR REPLACE INTO calls VALUES (?,?,?)",
                           [(host, r["key"], json.dumps(r)) for r in merged])
        return merged

    def accept(self, data: dict, label: str, local: bool = False) -> str:
        data = validate(data)  # Reject the entire payload before modifying the ledger.
        host = data["host_id"]
        self.save_records(host, data["records"])
        with self.connect() as db:
            db.execute("""INSERT INTO hosts VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                label=excluded.label, captured_at=excluded.captured_at, account=excluded.account
                WHERE excluded.captured_at >= hosts.captured_at""",
                       (host, label, data["captured_at"], json.dumps(data["account"]), int(local)))
        return host

    def source(self, identity: str, label: str, host: str | None, error: str | None):
        with self.connect() as db:
            db.execute("""INSERT INTO sources VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                host=coalesce(excluded.host,sources.host), label=excluded.label, status=excluded.status,
                last_success=coalesce(excluded.last_success,sources.last_success),error=excluded.error""",
                       (identity, host, label, "offline" if error else "online",
                        None if error else int(time.time() * 1000), error))

    def statuses(self) -> list:
        with self.connect() as db:
            hosts = [{"id": h, "label": label, "captured_at": captured, "account": json.loads(account),
                      "status": "local" if local else "removed", "last_success": captured if local else None}
                     for h, label, captured, account, local in db.execute("SELECT * FROM hosts ORDER BY local DESC,label")]
            sources = list(db.execute("SELECT * FROM sources ORDER BY id LIKE 'received:%' DESC"))
        for identity, host, label, status, success, error in sources:
            target = next((h for h in hosts if h["id"] == host), None)
            if target:
                if target["status"] != "local":
                    target.update(label=label, status=status, last_success=success, error=error)
            else:
                hosts.append({"id": identity, "label": label, "status": status, "last_success": success,
                              "captured_at": 0, "error": error, "account": {}})
        return hosts


def rex(*args: str) -> str:
    from .cli import _rex_exe
    return subprocess.run([_rex_exe(), "--timeout", "8s", *args], check=True,
                          capture_output=True, text=True, timeout=30).stdout


def receive(store: Store) -> None:
    inbox = store.directory / "inbox"
    inbox.mkdir(exist_ok=True)
    for path in inbox.glob("*.json"):
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict):
                raise ValueError("invalid snapshot")
            host = store.accept(data, str(data.get("label") or data["host_id"]))
            with store.connect() as db:
                db.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,NULL)",
                           ("received:" + host, host, str(data.get("label") or host), "received", data["captured_at"]))
        except (OSError, ValueError, KeyError):
            continue  # A malformed delivery cannot erase the previous ledger.


def sync(store: Store) -> None:
    receive(store)
    try:
        catalog = json.loads(rex("hosts", "--json"))
        sources = catalog["hosts"]
        if not isinstance(sources, list) or any(
            not isinstance(entry, dict) or not isinstance(entry.get("host"), dict)
            or not isinstance(entry["host"].get("id"), str)
            or not isinstance(entry["host"].get("endpoints"), list)
            or not all(isinstance(endpoint, str) for endpoint in entry["host"]["endpoints"])
            for entry in sources
        ):
            raise ValueError("invalid Rex host catalog")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        with store.connect() as db:
            db.execute("UPDATE sources SET status='unknown',error='Rex discovery unavailable' WHERE status!='removed' AND id NOT LIKE 'received:%'")
        return
    with store.connect() as db:
        db.execute("UPDATE sources SET status='removed',error=NULL WHERE id NOT LIKE 'received:%'")
    for entry in sources:
        host = entry["host"]
        label = host.get("label") or host["id"]
        error = "Host has no endpoint"
        for endpoint in host.get("endpoints", []):
            try:
                sessions = json.loads(rex("-S", endpoint, "ls", "--json"))["sessions"]
                if not sessions:
                    raise ValueError("Host has no session for file transfer")
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "snapshot.json"
                    rex("-S", endpoint, "cp", "-s", sessions[0]["session_id"],
                        ":.cache/agent-usage/snapshot.json", str(path))
                    data = json.loads(path.read_text())
                    identity = store.accept(data, label)
                store.source(host["id"], label, identity, None)
                local_snapshot = store.directory / "snapshot.json"
                if local_snapshot.exists():
                    try:
                        filename = local_id(store.directory) + ".json"
                        rex("-S", endpoint, "cp", "-s", sessions[0]["session_id"], str(local_snapshot),
                            ":.cache/agent-usage/inbox/" + filename)
                    except (OSError, subprocess.SubprocessError):
                        with store.connect() as db:
                            db.execute("UPDATE sources SET error='Usage received; sending local snapshot failed' WHERE id=?", (host["id"],))
                break
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
                error = f"Snapshot unavailable ({type(exc).__name__}); check collector and connection"
        else:
            store.source(host["id"], label, None, error)


def install_collector() -> Path:
    """Install a per-user launch agent; launchd prevents overlapping runs of this job."""
    import plistlib
    import sys
    if sys.platform != "darwin":
        raise RuntimeError("Automatic collector installation currently requires macOS")
    (Path.home() / ".cache/agent-usage").mkdir(parents=True, exist_ok=True)
    directory = Path.home() / "Library/LaunchAgents"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "dev.agent-usage.collector.plist"
    executable = shutil.which("agent-usage")
    if not executable:
        raise RuntimeError("Install agent-usage before installing the collector")
    content = {"Label": "dev.agent-usage.collector", "ProgramArguments": [executable, "build"],
               "StartInterval": 300, "RunAtLoad": True,
               "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
               "StandardErrorPath": str(Path.home() / ".cache/agent-usage/collector.log"),
               "StandardOutPath": "/dev/null"}
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/dev.agent-usage.collector"], capture_output=True)
    path.write_bytes(plistlib.dumps(content))
    # bootout may return before launchd has finished removing a running job.
    for attempt in range(10):
        loaded = subprocess.run(["launchctl", "bootstrap", domain, str(path)], capture_output=True, text=True)
        if loaded.returncode == 0:
            break
        if attempt == 9:
            raise RuntimeError(f"Could not load collector: {loaded.stderr.strip()}")
        time.sleep(0.5)
    return path
