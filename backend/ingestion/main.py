"""CLI: python -m ingestion.main ingest --file ... --doc-id ... --acl ..."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ingestion.pipeline import ingest_document
from shared.config import get_settings
from shared.logging import get_logger, setup_logging

_log = get_logger(__name__)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ingestion")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ing = sub.add_parser("ingest", help="Ingest one PDF")
    p_ing.add_argument("--file", required=True, type=Path)
    p_ing.add_argument("--doc-id", required=True)
    p_ing.add_argument("--title", required=True)
    p_ing.add_argument("--source-path", required=True)
    p_ing.add_argument("--classification", default="internal")
    p_ing.add_argument("--owner-dept", default=None)
    p_ing.add_argument("--acl", required=True, help="Comma-separated roles")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    setup_logging()
    settings = get_settings()

    if args.cmd == "ingest":
        acl = [t.strip() for t in args.acl.split(",") if t.strip()]
        result = ingest_document(
            settings,
            args.file,
            doc_id=args.doc_id,
            title=args.title,
            source_path=args.source_path,
            classification=args.classification,
            owner_dept=args.owner_dept,
            acl_tags=acl,
        )
        _log.info(
            "Ingested doc_id=%s pages=%d scanned=%d chunks=%d entities=%d embedder=%s",
            result.doc_id,
            result.pages,
            result.scanned_pages,
            result.chunks,
            result.entities,
            result.embedder,
        )
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
