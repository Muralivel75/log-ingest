"""logingest: a small, dependency-free log ingestion pipeline."""
from .parsers import LogRecord, ParseError, PARSERS, detect_format
from .pipeline import ingest, IngestStats

__all__ = ["LogRecord", "ParseError", "PARSERS", "detect_format", "ingest", "IngestStats"]
__version__ = "0.1.0"
