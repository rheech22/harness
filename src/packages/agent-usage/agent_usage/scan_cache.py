"""Cache parsed usage metadata; unchanged transcripts need not be read again."""
import json
import sqlite3
from pathlib import Path

# Increment when provider parsing semantics change.
PARSER_VERSION = 1


class ScanCache:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "scan.sqlite3"
        self.db = sqlite3.connect(path, timeout=30)
        self.db.execute("""CREATE TABLE IF NOT EXISTS files
            (provider TEXT, path TEXT, stamp TEXT, payload TEXT, PRIMARY KEY(provider,path))""")
        path.chmod(0o600)

    def read(self, provider: str, path: Path, reader):
        def stamp():
            stat = path.stat()
            # SQLite readers may have new data in a WAL without the main file changing.
            wal = path.with_name(path.name + "-wal")
            wal_stat = wal.stat() if wal.exists() else None
            return json.dumps([PARSER_VERSION, stat.st_ino, stat.st_size, stat.st_mtime_ns,
                               [wal_stat.st_size, wal_stat.st_mtime_ns] if wal_stat else None])
        before = stamp()
        row = self.db.execute("SELECT stamp,payload FROM files WHERE provider=? AND path=?",
                              (provider, str(path))).fetchone()
        if row and row[0] == before:
            value = json.loads(row[1])
            if provider == "antigravity":
                value[1] = {int(k): v for k, v in value[1].items()}
            return value
        value = reader(path)
        if before == stamp():
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?)",
                                (provider, str(path), before, json.dumps(value)))
        return value

    def close(self):
        self.db.close()
