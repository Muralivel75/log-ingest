"""Command-line entry point: `python -m logingest ...`"""
from __future__ import annotations

import argparse
import logging
import sys

from .parsers import PARSERS, LEVELS
from .pipeline import ingest
from .sinks import JSONLinesSink, SQLiteSink


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="logingest",
        description="Parse, normalize and load log files into SQLite or JSON Lines.")
    p.add_argument("files", nargs="*", help="log files to ingest (default: stdin)")
    p.add_argument("-f", "--format", default="auto", choices=["auto", *PARSERS],
                   help="input format (default: auto-detect per line)")
    p.add_argument("--db", help="write to this SQLite database instead of stdout")
    p.add_argument("--min-level", choices=sorted(LEVELS), help="drop records below this level")
    p.add_argument("--batch-size", type=int, default=500)
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def _iter_inputs(paths: list[str]):
    if not paths:
        yield from sys.stdin
        return
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fh:
            yield from fh


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)

    sink = SQLiteSink(args.db) if args.db else JSONLinesSink()
    try:
        stats = ingest(_iter_inputs(args.files), sink, fmt=args.format,
                       min_level=args.min_level, batch_size=args.batch_size)
    finally:
        sink.close()

    print(stats.summary(), file=sys.stderr)
    for err in stats.errors:
        print(f"  skipped {err}", file=sys.stderr)
    return 1 if stats.parsed == 0 and stats.lines_read > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
