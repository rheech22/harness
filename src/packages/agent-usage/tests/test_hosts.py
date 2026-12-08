import json
import subprocess
import time

import pytest

from agent_usage import collect, hosts
from agent_usage.records import record, merge_copies


def snapshot(identity="home", count=10, key="codex:resp:1", captured=None):
    return {"version": 1, "host_id": identity, "captured_at": captured or int(time.time()*1000),
            "records": [record("codex", "gpt-test", "session", int(time.time()*1000), key, uncached=count)],
            "account": {"limits": [], "plans": {}, "reset_credits": [], "reset_credit_sources": []}}


def test_ledger_keeps_deleted_logs_and_merges_updated_copies(tmp_path):
    store = hosts.Store(tmp_path)
    store.accept(snapshot(count=10), "home")
    store.accept(snapshot(count=20), "home")
    store.accept(snapshot(count=5), "home")
    empty = snapshot()
    empty["records"] = []
    store.accept(empty, "home")
    assert [r["uncached"] for r in hosts.Store(tmp_path).records("home")] == [20]
    store.accept(snapshot("office", count=15), "office")
    merged = merge_copies(store.records("home") + store.records("office"))
    assert len(merged) == 1
    assert merged[0]["uncached"] == 20


@pytest.mark.parametrize("bad", [float("nan"), -1, "10", True])
def test_invalid_snapshot_leaves_existing_records_unchanged(tmp_path, bad):
    store = hosts.Store(tmp_path)
    store.accept(snapshot(), "home")
    data = snapshot(count=20)
    data["records"].append(dict(data["records"][0], key="new", uncached=bad))
    with pytest.raises(ValueError):
        store.accept(data, "home")
    assert [r["uncached"] for r in store.records("home")] == [10]


def test_offline_reconnect_new_and_removed_hosts(tmp_path, monkeypatch):
    store = hosts.Store(tmp_path)
    catalog = [{"host": {"id": "registered", "label": "Home", "endpoints": ["https://home"]}}]
    offline = False
    count = 10

    def rex(*args):
        if args == ("hosts", "--json"):
            return json.dumps({"hosts": catalog})
        if offline:
            raise subprocess.TimeoutExpired("rex", 30)
        if "ls" in args:
            return json.dumps({"sessions": [{"session_id": "s"}]})
        from pathlib import Path
        Path(args[-1]).write_text(json.dumps(snapshot(count=count)))
        return ""

    monkeypatch.setattr(hosts, "rex", rex)
    hosts.sync(store)
    assert store.statuses()[0]["status"] == "online"
    success = store.statuses()[0]["last_success"]
    offline = True
    hosts.sync(store)
    assert store.statuses()[0]["status"] == "offline"
    assert store.statuses()[0]["last_success"] == success
    assert store.records("home")[0]["uncached"] == 10
    offline = False
    count = 30
    hosts.sync(store)
    assert store.statuses()[0]["status"] == "online"
    assert store.records("home")[0]["uncached"] == 30
    catalog.clear()
    hosts.sync(store)
    assert store.statuses()[0]["status"] == "removed"
    assert store.records("home")[0]["uncached"] == 30
    catalog.append({"host": {"id": "new", "label": "Laptop", "endpoints": ["https://new"]}})
    offline = True
    hosts.sync(store)
    assert [(h["label"], h["status"]) for h in store.statuses()] == [("Home", "removed"), ("Laptop", "offline")]


def test_combined_build_deduplicates_and_keeps_limits_per_host(tmp_path, monkeypatch):
    data = snapshot()
    data["account"]["limits"] = [{"provider": "codex", "name": "Weekly", "used_percent": 20}]
    hosts.Store(tmp_path).accept(data, "home")
    monkeypatch.setattr(collect, "scan", lambda *_: (data["records"], None, []))
    monkeypatch.setattr(collect.pricing, "load", lambda *a, **kw: {})
    monkeypatch.setattr(hosts, "sync", lambda _: None)
    result = collect.build(False, False, tmp_path)
    col = result["columns"].index("uncached")
    assert sum(row[col] for row in result["daily"]) == 10
    assert len(result["host_views"]) == 2
    assert result["limits"] == []
    assert all(v["limits"] == [] for v in result["host_views"].values())
    assert hosts.validate(json.loads((tmp_path / "snapshot.json").read_text()))["records"][0]["uncached"] == 10


def test_identity_survives_restart_and_old_snapshot_cannot_replace_limits(tmp_path):
    assert hosts.local_id(tmp_path) == hosts.local_id(tmp_path)
    store = hosts.Store(tmp_path)
    now = int(time.time()*1000)
    latest = snapshot(captured=now)
    latest["account"]["plans"] = {"codex": "pro"}
    store.accept(latest, "home")
    store.accept(snapshot(captured=now-1000), "home")
    assert store.statuses()[0]["account"]["plans"] == {"codex": "pro"}


def test_received_snapshot_is_imported_without_reverse_host_registration(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    incoming = snapshot("office", 42)
    incoming["label"] = "Office"
    (inbox / "office.json").write_text(json.dumps(incoming))
    (inbox / "broken.json").write_text("{")
    monkeypatch.setattr(hosts, "rex", lambda *args: '{"hosts": []}')
    store = hosts.Store(tmp_path)
    hosts.sync(store)
    assert store.records("office")[0]["uncached"] == 42
    assert store.statuses()[0]["status"] == "received"
    (inbox / "office.json").unlink()
    hosts.sync(store)
    assert store.records("office")[0]["uncached"] == 42
    assert store.statuses()[0]["last_success"] == incoming["captured_at"]


def test_scan_cache_reuses_unchanged_files_and_reparses_changes(tmp_path):
    from agent_usage.scan_cache import ScanCache
    path = tmp_path / "usage.jsonl"
    path.write_text("one")
    reads = []
    def reader(file):
        reads.append(file.read_text())
        return [len(reads)]
    cache = ScanCache(tmp_path)
    assert cache.read("claude", path, reader) == [1]
    assert cache.read("claude", path, reader) == [1]
    path.write_text("longer")
    assert cache.read("claude", path, reader) == [2]
    path.with_name(path.name + "-wal").write_text("new SQLite data")
    assert cache.read("claude", path, reader) == [3]
    cache.close()
    assert reads == ["one", "longer", "longer"]


@pytest.mark.parametrize("window", [None, {}, {"provider": "codex", "name": "Weekly", "used_percent": "bad"}])
def test_malformed_limits_do_not_replace_a_valid_host(tmp_path, window):
    store = hosts.Store(tmp_path)
    store.accept(snapshot(), "home")
    incoming = snapshot(count=99)
    incoming["account"]["limits"] = [window]
    with pytest.raises(ValueError):
        store.accept(incoming, "home")
    assert store.records("home")[0]["uncached"] == 10


def test_inbox_cannot_hide_failed_rex_connection(tmp_path, monkeypatch):
    store = hosts.Store(tmp_path)
    store.accept(snapshot(), "home")
    store.source("registered", "Home", "home", None)
    success = store.statuses()[0]["last_success"]
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "home.json").write_text(json.dumps(snapshot()))
    def rex(*args):
        if args == ("hosts", "--json"):
            return json.dumps({"hosts": [{"host": {"id": "registered", "label": "Home", "endpoints": ["https://home"]}}]})
        raise subprocess.TimeoutExpired("rex", 30)
    monkeypatch.setattr(hosts, "rex", rex)
    hosts.sync(store)
    status = store.statuses()[0]
    assert status["status"] == "offline"
    assert status["last_success"] == success
    assert status["error"]


@pytest.mark.parametrize("catalog", [{"hosts": [{}]}, {"hosts": None}, []])
def test_invalid_catalog_preserves_known_hosts(tmp_path, monkeypatch, catalog):
    store = hosts.Store(tmp_path)
    store.accept(snapshot(), "home")
    store.source("registered", "Home", "home", None)
    monkeypatch.setattr(hosts, "rex", lambda *args: json.dumps(catalog))
    hosts.sync(store)
    assert store.statuses()[0]["status"] == "unknown"
    assert store.records("home")[0]["uncached"] == 10


def test_non_object_inbox_snapshot_does_not_abort_sync(tmp_path, monkeypatch):
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "bad.json").write_text("[]")
    monkeypatch.setattr(hosts, "rex", lambda *args: '{"hosts": []}')
    hosts.sync(hosts.Store(tmp_path))
