"""Parsers that turn raw log lines into normalized LogRecord objects.

Supported formats:
  * json     - one JSON object per line (structured app logs)
  * combined - Apache/Nginx "combined" access log format
  * syslog   - RFC 3164 style syslog lines
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable, Optional

LEVELS = {"debug", "info", "warning", "error", "critical"}
_LEVEL_ALIASES = {"warn": "warning", "err": "error", "fatal": "critical", "crit": "critical"}


@dataclass
class LogRecord:
    timestamp: str            # ISO-8601, UTC
    level: str                # one of LEVELS
    source: str               # format the line came from
    message: str
    host: Optional[str] = None
    attributes: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class ParseError(ValueError):
    """Raised when a line cannot be parsed by the chosen parser."""


def normalize_level(raw: Optional[str]) -> str:
    if not raw:
        return "info"
    lvl = str(raw).strip().lower()
    lvl = _LEVEL_ALIASES.get(lvl, lvl)
    return lvl if lvl in LEVELS else "info"


def _to_utc_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------- JSON
def parse_json(line: str) -> LogRecord:
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ParseError("JSON line is not an object")

    ts_raw = obj.pop("timestamp", None) or obj.pop("time", None) or obj.pop("ts", None)
    if ts_raw is None:
        raise ParseError("missing timestamp")
    try:
        if isinstance(ts_raw, (int, float)):
            ts = datetime.fromtimestamp(ts_raw, tz=timezone.utc)
        else:
            ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
    except (ValueError, OSError) as exc:
        raise ParseError(f"bad timestamp {ts_raw!r}") from exc

    level = normalize_level(obj.pop("level", None) or obj.pop("severity", None))
    message = str(obj.pop("message", None) or obj.pop("msg", ""))
    host = obj.pop("host", None)
    return LogRecord(_to_utc_iso(ts), level, "json", message, host, obj)


# ------------------------------------------------------- Apache/Nginx
_COMBINED_RE = re.compile(
    r'(?P<ip>\S+) \S+ (?P<user>\S+) \[(?P<time>[^\]]+)\] '
    r'"(?P<method>[A-Z]+) (?P<path>\S+) (?P<proto>[^"]+)" '
    r'(?P<status>\d{3}) (?P<size>\d+|-)'
    r'(?: "(?P<referer>[^"]*)" "(?P<agent>[^"]*)")?'
)


def parse_combined(line: str) -> LogRecord:
    m = _COMBINED_RE.match(line)
    if not m:
        raise ParseError("line does not match combined log format")
    g = m.groupdict()
    try:
        ts = datetime.strptime(g["time"], "%d/%b/%Y:%H:%M:%S %z")
    except ValueError as exc:
        raise ParseError(f"bad timestamp {g['time']!r}") from exc

    status = int(g["status"])
    level = "error" if status >= 500 else "warning" if status >= 400 else "info"
    attrs = {
        "client_ip": g["ip"],
        "method": g["method"],
        "path": g["path"],
        "protocol": g["proto"],
        "status": status,
        "bytes": 0 if g["size"] == "-" else int(g["size"]),
    }
    if g["user"] != "-":
        attrs["user"] = g["user"]
    if g.get("referer") not in (None, "-", ""):
        attrs["referer"] = g["referer"]
    if g.get("agent"):
        attrs["user_agent"] = g["agent"]
    msg = f'{g["method"]} {g["path"]} {status}'
    return LogRecord(_to_utc_iso(ts), level, "combined", msg, None, attrs)


# -------------------------------------------------------------- syslog
_SYSLOG_RE = re.compile(
    r"(?:<(?P<pri>\d{1,3})>)?"
    r"(?P<time>[A-Z][a-z]{2} [ \d]\d \d{2}:\d{2}:\d{2}) "
    r"(?P<host>\S+) "
    r"(?P<app>[^:\[\s]+)(?:\[(?P<pid>\d+)\])?: "
    r"(?P<msg>.*)"
)
_SYSLOG_SEVERITY = ["critical", "critical", "critical", "error", "warning", "info", "info", "debug"]


def parse_syslog(line: str, year: Optional[int] = None) -> LogRecord:
    m = _SYSLOG_RE.match(line)
    if not m:
        raise ParseError("line does not match syslog format")
    g = m.groupdict()
    year = year or datetime.now(timezone.utc).year
    try:
        ts = datetime.strptime(f"{year} {g['time']}", "%Y %b %d %H:%M:%S")
    except ValueError as exc:
        raise ParseError(f"bad timestamp {g['time']!r}") from exc

    attrs: dict = {"app": g["app"]}
    if g["pid"]:
        attrs["pid"] = int(g["pid"])
    if g["pri"] is not None:
        pri = int(g["pri"])
        attrs["facility"] = pri // 8
        level = _SYSLOG_SEVERITY[pri % 8]
    else:
        level = "info"
    return LogRecord(_to_utc_iso(ts), level, "syslog", g["msg"], g["host"], attrs)


# ------------------------------------------------------------ registry
PARSERS: dict[str, Callable[[str], LogRecord]] = {
    "json": parse_json,
    "combined": parse_combined,
    "syslog": parse_syslog,
}


def detect_format(line: str) -> str:
    """Guess which parser fits a line. Raises ParseError if none do."""
    for name in ("json", "combined", "syslog"):
        try:
            PARSERS[name](line)
            return name
        except ParseError:
            continue
    raise ParseError("could not detect log format")
