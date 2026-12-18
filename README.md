# logingest

A small, dependency-free log ingestion pipeline in Python. It reads raw log
files in several common formats, normalizes every line into one schema, and
loads the result into SQLite or streams it out as JSON Lines.

```
raw lines ──► parse (auto-detect) ──► normalize ──► filter by level ──► batch ──► sink
                json / combined / syslog                                     SQLite | JSONL
```

## Features

- **Three input formats**, auto-detected per line, so mixed files work:
  - `json` – structured app logs (`timestamp`/`time`/`ts`, `level`/`severity`, `message`/`msg`; ISO-8601 or epoch seconds)
  - `combined` – Apache/Nginx access logs (HTTP status mapped to a level: 5xx → error, 4xx → warning)
  - `syslog` – RFC 3164 lines, with severity and facility taken from the `<PRI>` header
- **One normalized schema**: UTC ISO-8601 timestamp, level, source, host, message, plus a free-form `attributes` dict
- **Fault tolerant**: bad lines are counted and reported, never fatal
- **Batched writes**: one SQLite transaction per batch, indexed on timestamp and level
- **Streaming**: input is processed lazily, so large files don't need to fit in memory
- **No dependencies**: standard library only (Python 3.10+)

## Quick start

```bash
git clone https://github.com/Muralivel75/log-ingest.git
cd log-ingest

# Stream normalized JSON Lines to stdout
python -m logingest samples/mixed.log

# Keep only warnings and above, load into SQLite
python -m logingest samples/mixed.log --min-level warning --db logs.db
sqlite3 logs.db "SELECT timestamp, level, message FROM logs ORDER BY timestamp;"

# Read from stdin with an explicit format
tail -f /var/log/nginx/access.log | python -m logingest -f combined --db access.db
```

A run summary goes to stderr:

```
read=7 parsed=6 filtered=3 failed=1 batches=1
  skipped line 7: could not detect log format
```

## Output schema

| field        | example                               |
|--------------|---------------------------------------|
| `timestamp`  | `2026-12-01T10:16:05+00:00`           |
| `level`      | `debug` · `info` · `warning` · `error` · `critical` |
| `source`     | `json` · `combined` · `syslog`        |
| `host`       | `db-1` (if present)                   |
| `message`    | `POST /api/orders 503`                |
| `attributes` | `{"status": 503, "client_ip": "10.0.0.7", ...}` |

## Using it as a library

```python
from logingest import ingest
from logingest.sinks import SQLiteSink

sink = SQLiteSink("logs.db")
with open("app.log") as fh:
    stats = ingest(fh, sink, fmt="auto", min_level="info", batch_size=1000)
sink.close()
print(stats.summary())
```

Any object with `write_batch(records)` and `close()` can be a sink, so adding
a new destination (Postgres, Elasticsearch, S3, a message queue) is a single class.

## Project layout

```
logingest/
  parsers.py   # format parsers + LogRecord schema + auto-detection
  pipeline.py  # parse → filter → batch → sink, with run statistics
  sinks.py     # SQLiteSink, JSONLinesSink
  cli.py       # command-line interface
samples/       # example mixed-format log
tests/         # unit tests
```

## Tests

```bash
python -m unittest discover -s tests -v
```

## Ideas for next steps

- Follow mode (`--follow`) that tails files and handles rotation
- Postgres / Elasticsearch sinks
- Pluggable custom regex formats from a config file
- Dead-letter file for unparseable lines

## License

MIT
