import io
import json
import os
import tempfile
import unittest

from logingest.parsers import (ParseError, detect_format, normalize_level,
                               parse_combined, parse_json, parse_syslog)
from logingest.pipeline import ingest
from logingest.sinks import JSONLinesSink, SQLiteSink

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "samples", "mixed.log")


class ParserTests(unittest.TestCase):
    def test_json_basic(self):
        r = parse_json('{"timestamp":"2026-12-01T10:15:00Z","level":"ERROR","message":"boom","k":1}')
        self.assertEqual(r.level, "error")
        self.assertEqual(r.message, "boom")
        self.assertEqual(r.attributes, {"k": 1})
        self.assertTrue(r.timestamp.startswith("2026-12-01T10:15:00"))

    def test_json_epoch_and_aliases(self):
        r = parse_json('{"ts": 0, "severity": "warn", "msg": "x"}')
        self.assertEqual(r.timestamp, "1970-01-01T00:00:00+00:00")
        self.assertEqual(r.level, "warning")

    def test_json_errors(self):
        for bad in ("not json", "[1,2]", '{"message":"no time"}'):
            with self.assertRaises(ParseError):
                parse_json(bad)

    def test_combined(self):
        r = parse_combined('1.2.3.4 - - [01/Dec/2026:10:16:01 +0100] '
                           '"GET /x HTTP/1.1" 404 12 "-" "ua"')
        self.assertEqual(r.level, "warning")
        self.assertEqual(r.attributes["status"], 404)
        self.assertEqual(r.attributes["user_agent"], "ua")
        self.assertEqual(r.timestamp, "2026-12-01T09:16:01+00:00")

    def test_combined_5xx_is_error(self):
        r = parse_combined('1.2.3.4 - - [01/Dec/2026:10:16:01 +0000] "GET / HTTP/1.1" 500 -')
        self.assertEqual(r.level, "error")
        self.assertEqual(r.attributes["bytes"], 0)

    def test_syslog_with_priority(self):
        r = parse_syslog("<11>Dec  1 10:17:30 db-1 postgres[2211]: oops", year=2026)
        self.assertEqual(r.level, "error")         # 11 % 8 == 3 -> error
        self.assertEqual(r.host, "db-1")
        self.assertEqual(r.attributes, {"app": "postgres", "pid": 2211, "facility": 1})

    def test_detect(self):
        self.assertEqual(detect_format('{"time":"2026-01-01T00:00:00","msg":"x"}'), "json")
        self.assertEqual(detect_format("Dec  1 10:18:02 h app: hi"), "syslog")
        with self.assertRaises(ParseError):
            detect_format("nonsense")

    def test_normalize_level(self):
        self.assertEqual(normalize_level("FATAL"), "critical")
        self.assertEqual(normalize_level(None), "info")
        self.assertEqual(normalize_level("weird"), "info")


class PipelineTests(unittest.TestCase):
    def _lines(self):
        with open(SAMPLE) as fh:
            return fh.readlines()

    def test_jsonl_sink_and_stats(self):
        out = io.StringIO()
        stats = ingest(self._lines(), JSONLinesSink(out), batch_size=2)
        self.assertEqual(stats.lines_read, 7)
        self.assertEqual(stats.parsed, 6)
        self.assertEqual(stats.failed, 1)
        self.assertEqual(stats.batches, 3)
        rows = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual({r["source"] for r in rows}, {"json", "combined", "syslog"})

    def test_min_level_filter(self):
        out = io.StringIO()
        stats = ingest(self._lines(), JSONLinesSink(out), min_level="warning")
        self.assertEqual(stats.parsed - stats.filtered, len(out.getvalue().splitlines()))
        self.assertEqual(stats.filtered, 3)

    def test_sqlite_sink(self):
        with tempfile.TemporaryDirectory() as d:
            sink = SQLiteSink(os.path.join(d, "logs.db"))
            ingest(self._lines(), sink)
            self.assertEqual(sink.count(), 6)
            sink.close()

    def test_bad_format_rejected(self):
        with self.assertRaises(ValueError):
            ingest([], JSONLinesSink(io.StringIO()), fmt="xml")


if __name__ == "__main__":
    unittest.main()
