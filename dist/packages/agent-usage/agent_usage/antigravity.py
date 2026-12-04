"""Antigravity: conversation SQLite databases holding protobuf metadata.

Each conversation is a .db with gen_metadata (one row per model generation) and steps
(one row per agent step). Both carry a usage submessage: field 1 model id, 2 uncached input,
3 output, 4 cache write, 5 cache read, 9 reasoning, 10 other output, and 7/11/12 call ids.
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from .records import Record, record

# Offline names for model ids that the metadata leaves unnamed.
MODEL_IDS = {
    246: "gemini-2.5-pro", 312: "gemini-2.5-flash", 313: "gemini-2.5-flash-thinking", 329: "gemini-2.5-flash-thinking",
    330: "gemini-2.5-flash-lite", 281: "claude-sonnet-4", 282: "claude-sonnet-4", 290: "claude-opus-4", 291: "claude-opus-4",
    333: "claude-sonnet-4-5", 334: "claude-sonnet-4-5", 340: "claude-haiku-4-5", 341: "claude-haiku-4-5",
    342: "gpt-oss-120b-medium", 1026: "claude-opus-4-6", 1035: "claude-sonnet-4-6", 1016: "gemini-3.1-pro",
    1036: "gemini-3.1-pro", 1037: "gemini-3.1-pro", 1018: "gemini-3-flash-preview", 1084: "gemini-3-flash-preview",
    1047: "gemini-3-flash-preview", 1020: "gemini-3.5-flash-medium", 1021: "gemini-3.1-flash-image",
    1050: "gemini-3.1-flash-lite", 1071: "gemini-3.6-flash-high", 1072: "gemini-3.6-flash-medium",
    1073: "gemini-3.6-flash-low", 1132: "gemini-3.5-flash-high", 1133: "gemini-3.5-flash-high",
    1187: "gemini-3.5-flash-extra-low", 1196: "gemini-3.6-flash", 1266: "gemini-3.6-flash",
    1298: "gemini-3.7-flash-high", 1299: "gemini-3.7-flash-medium", 1300: "gemini-3.7-flash-low",
    1301: "gemini-3.7-flash-tiered", 1318: "gemini-3.8-flash-high", 1319: "gemini-3.8-flash-medium",
    1320: "gemini-3.8-flash-low", 1322: "gemini-3.8-flash-tiered", 1402: "claude-opus-5-5", 1417: "gemini-4-argon",
    1418: "gemini-4-argon", 1419: "gemini-4-argon", 1427: "gemini-4-carbon", 1437: "gemini-4-carbon",
    1525: "gemini-4-hydrogen", 1526: "gemini-4-hydrogen", 1527: "gemini-4-hydrogen", 1532: "gemini-4-neon",
    1533: "gemini-4-neon", 1537: "gemini-pro-orchestrator-neon", 1667: "gemini-pro-orchestrator",
    1669: "gemini-4-hydrogen-orchestrator", 1681: "gemini-pro-orchestrator-argon",
}

CONCRETE = re.compile(r"^(?:gemini-\d|claude-(?:sonnet|opus|haiku)-\d|gpt-)")
GENERIC_FLASH = re.compile(r"^gemini-3-flash-(?:agent(?:-[ab])?|[ab])$")


def roots() -> list[Path]:
    configured = os.environ.get("ANTIGRAVITY_DATA_DIR")
    if configured:
        bases = [Path(p.strip()).expanduser() for p in configured.split(",") if p.strip()]
    else:
        home = Path.home()
        bases = [home / ".gemini" / name for name in ("antigravity", "antigravity-cli", "antigravity-ide", "antigravity-backup")]
        bases.append(home / ".config" / "antigravity")
    return [b / "conversations" if (b / "conversations").is_dir() else b for b in bases if b.is_dir()]


def files() -> list[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for base in roots():
        for p in sorted(base.rglob("*.db")):
            real = p.resolve()
            if real not in seen:
                seen.add(real)
                out.append(p)
    return out


# --- protobuf ---------------------------------------------------------------

def fields(data: bytes) -> dict[int, list]:
    out: dict[int, list] = {}
    i, n = 0, len(data)

    def varint() -> int:
        nonlocal i
        value, shift = 0, 0
        while True:
            if i >= n or shift > 63:
                raise ValueError("bad varint")
            b = data[i]
            i += 1
            value |= (b & 0x7F) << shift
            if b < 0x80:
                return value
            shift += 7

    while i < n:
        tag = varint()
        number, wire = tag >> 3, tag & 7
        if number == 0:
            raise ValueError("bad field")
        if wire == 0:
            value: int | bytes = varint()
        elif wire in (1, 2, 5):
            length = varint() if wire == 2 else (8 if wire == 1 else 4)
            if length > n - i:
                raise ValueError("truncated field")
            value = data[i:i + length]
            i += length
            if wire != 2:
                continue
        else:
            raise ValueError("unsupported wire type")
        out.setdefault(number, []).append(value)
    return out


def num(f: dict, k: int) -> int:
    v = f.get(k, [None])[0]
    return v if isinstance(v, int) else 0


def raw(f: dict, k: int) -> bytes | None:
    v = f.get(k, [None])[0]
    return v if isinstance(v, bytes) else None


def nested(f: dict, k: int) -> dict:
    b = raw(f, k)
    return fields(b) if b is not None else {}


def text(f: dict, k: int) -> str:
    b = raw(f, k)
    try:
        return b.decode("utf-8").strip() if b is not None else ""
    except UnicodeDecodeError:
        return ""


def timestamp_ms(f: dict) -> int | None:
    seconds = num(f, 1)
    return seconds * 1000 + num(f, 2) // 1_000_000 if seconds > 0 else None


# --- models -----------------------------------------------------------------

def model_name(name: str) -> str:
    if not name:
        return ""
    n = re.sub(r"\s*\(([^)]*)\)\s*$", r"-\1", name.lower())
    n = re.sub(r"\s+", "-", n)
    if n.startswith("claude-"):
        n = re.sub(r"^claude-(\d+(?:\.\d+)?)-(sonnet|opus|haiku)", r"claude-\2-\1", n).replace(".", "-")
    return n


def is_concrete(model: str) -> bool:
    return bool(CONCRETE.match(model)) and not GENERIC_FLASH.match(model)


def rate_model(model: str) -> str:
    """Effort and routing variants are priced as their base model."""
    if GENERIC_FLASH.match(model):
        return "gemini-3.5-flash"
    special = {
        "gemini-3.7-flash-safety-le": "gemini-3.7-flash",
        "gemini-pro-orchestrator-neon": "gemini-4-neon",
        "gemini-pro-orchestrator-argon": "gemini-4-argon",
        "gemini-pro-orchestrator-g1-pro": "gemini-4-argon",
        "gemini-pro-orchestrator": "gemini-4-carbon",
    }
    if model in special:
        return special[model]
    base = re.sub(r"-(?:extra-low|low|medium|high|tiered|control|thinking|agent|orchestrator|trial|n|r)$", "", model)
    return "gemini-3-flash-preview" if base == "gemini-3-flash" else base


def _metadata(blob: bytes, step: bool) -> dict:
    root_f = fields(blob)
    data = root_f if step else nested(root_f, 1)
    model_f = nested(data, 24) if step else data
    usages = []
    primary = raw(data, 9 if step else 4)
    if primary is not None:
        usages.append(fields(primary))
    for retry in data.get(28 if step else 17, []):
        if isinstance(retry, bytes):
            u = raw(fields(retry), 2)
            if u is not None:
                usages.append(fields(u))
    names = [model_name(text(model_f, 12 if step else 19)), model_name(text(model_f, 8 if step else 21))]
    model = next((n for n in names if is_concrete(n)), None) or next((n for n in names if n and not re.match(r"^model[_-]", n)), "")
    model_id = num(model_f, 1 if step else 3) or (num(usages[0], 1) if usages else 0)
    ts = (timestamp_ms(nested(data, 8)) or timestamp_ms(nested(data, 1))) if step else timestamp_ms(nested(nested(data, 9), 4))
    return {"model": model, "model_id": model_id, "ts": ts, "usages": usages}


def read(path: Path) -> tuple[list[dict], dict[int, str]]:
    """Usage candidates in one database, and the model names it reveals by id."""
    session = path.stem
    fallback_ts = int(path.stat().st_mtime * 1000)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.1)
    try:
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        if "gen_metadata" not in tables and "steps" not in tables:
            return [], {}  # e.g. the conversation_summaries.db index
        generations = [(idx, _metadata(b, False)) for idx, b in con.execute("select idx, data from gen_metadata order by idx") if b] if "gen_metadata" in tables else []
        steps = [(idx, _metadata(b, True)) for idx, b in con.execute("select idx, metadata from steps order by idx") if b] if "steps" in tables else []
        trajectory_ts = None
        if "trajectory_metadata_blob" in tables:
            for (b,) in con.execute("select data from trajectory_metadata_blob"):
                if b and trajectory_ts is None:
                    trajectory_ts = timestamp_ms(nested(fields(b), 2))
    finally:
        con.close()

    models: dict[int, str] = {}
    for _, m in generations + steps:
        if m["model_id"] > 0 and is_concrete(m["model"]):
            models.setdefault(m["model_id"], m["model"])

    by_gen = dict(generations)
    candidates: list[dict] = []
    for source, entries in (("step", steps), ("generation", generations)):
        for index, (idx, m) in enumerate(entries):
            for usage_index, u in enumerate(m["usages"]):
                model_id = num(u, 1) or m["model_id"]
                gen = by_gen.get(idx) if source == "step" else None
                matches = lambda meta: model_id == 0 or meta["model_id"] == model_id  # noqa: E731
                model = m["model"] if matches(m) and m["model"] else (gen["model"] if gen and matches(gen) else "")
                output = max(num(u, 3), num(u, 9) + num(u, 10))
                tokens = {"uncached": num(u, 2), "cached": num(u, 5), "cache_write": num(u, 4),
                          "output": output, "reasoning": min(output, num(u, 9))}
                if tokens["uncached"] + tokens["cached"] + tokens["cache_write"] + output == 0:
                    continue
                keys = [f"antigravity:{k}:{text(u, k)}" for k in (11, 12, 7) if text(u, k)]
                candidates.append({
                    "session": session,
                    "ts": m["ts"] or trajectory_ts or fallback_ts,
                    "ts_quality": 2 if m["ts"] else (1 if trajectory_ts else 0),
                    "model": model, "model_id": model_id,
                    "model_quality": 4 if is_concrete(model) else (1 if model else 0),
                    "keys": keys or [f"antigravity:{session}:{source}:{index}:{usage_index}"],
                    **tokens,
                })
    return candidates, models


def resolve(candidates: list[dict], models: dict[int, str]) -> list[Record]:
    """Name each candidate and merge candidates that share any call id."""
    parent = list(range(len(candidates)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    owner: dict[str, int] = {}
    for i, c in enumerate(candidates):
        if c["model_quality"] < 4:
            learned = models.get(c["model_id"])
            if learned:
                c["model"], c["model_quality"] = learned, 3
            elif c["model_id"] in MODEL_IDS:
                c["model"], c["model_quality"] = MODEL_IDS[c["model_id"]], 2
            elif not c["model"]:
                c["model"] = f"antigravity-model-{c['model_id']}" if c["model_id"] else "antigravity-unknown"
        for k in c["keys"]:
            if k in owner:
                a, b = find(owner[k]), find(i)
                if a != b:
                    parent[b] = a
            else:
                owner[k] = i

    groups: dict[int, list[dict]] = {}
    for i, c in enumerate(candidates):
        groups.setdefault(find(i), []).append(c)
    out: list[Record] = []
    for members in groups.values():
        best_model = max(members, key=lambda c: c["model_quality"])
        best_time = max(members, key=lambda c: (c["ts_quality"], -c["ts"]))
        first = members[0]
        tokens = {f: max(c[f] for c in members) for f in ("uncached", "cached", "cache_write", "output", "reasoning")}
        out.append(record("antigravity", best_model["model"], first["session"], best_time["ts"], first["keys"][0], **tokens))
    return out
