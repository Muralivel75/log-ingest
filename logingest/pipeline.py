"""Ingestion pipeline: read -> parse -> filter -> batch -> sink."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional, Protocol

from .parsers import PARSERS, LEVELS, LogRecord, ParseError, detect_format

log = logging.getLogger(__name__)
_LEVEL_ORDER = ["debug", "info", "warning", "error", "critical"]


class Sink(Protocol):
    def write_batch(self, records: list[LogRecord]) -> None: ...
    def close(self) -> None: ...


@dataclass
class IngestStats:
    lines_read: int = 0
    parsed: int = 0
    filtered: int = 0
    failed: int = 0
    batches: int = 0
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (f"read={self.lines_read} parsed={self.parsed} "
                f"filtered={self.filtered} failed={self.failed} batches={self.batches}")


def parse_lines(lines: Iterable[str], fmt: str, stats: IngestStats,
                max_errors_kept: int = 20) -> Iterator[LogRecord]:
    parser = None if fmt == "auto" else PARSERS[fmt]
    for lineno, raw in enumerate(lines, start=1):
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        stats.lines_read += 1
        try:
            p = parser or PARSERS[detect_format(line)]
            rec = p(line)
        except ParseError as exc:
            stats.failed += 1
            if len(stats.errors) < max_errors_kept:
                stats.errors.append(f"line {lineno}: {exc}")
            continue
        stats.parsed += 1
        yield rec


def batched(records: Iterable[LogRecord], size: int) -> Iterator[list[LogRecord]]:
    batch: list[LogRecord] = []
    for rec in records:
        batch.append(rec)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def ingest(lines: Iterable[str], sink: Sink, fmt: str = "auto",
           min_level: Optional[str] = None, batch_size: int = 500) -> IngestStats:
    if fmt != "auto" and fmt not in PARSERS:
        raise ValueError(f"unknown format {fmt!r}; choose from auto, {', '.join(PARSERS)}")
    if min_level and min_level not in LEVELS:
        raise ValueError(f"unknown level {min_level!r}")
    threshold = _LEVEL_ORDER.index(min_level) if min_level else 0

    stats = IngestStats()

    def keep(recs: Iterable[LogRecord]) -> Iterator[LogRecord]:
        for r in recs:
            if _LEVEL_ORDER.index(r.level) >= threshold:
                yield r
            else:
                stats.filtered += 1

    for batch in batched(keep(parse_lines(lines, fmt, stats)), batch_size):
        sink.write_batch(batch)
        stats.batches += 1
        log.debug("wrote batch of %d", len(batch))
    return stats
