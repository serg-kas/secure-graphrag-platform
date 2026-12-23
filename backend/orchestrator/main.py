"""CLI: python -m orchestrator.main ask --query "..." --roles finance,admin"""

from __future__ import annotations

import argparse
import sys

from orchestrator.graph import run_agent
from shared.config import get_settings
from shared.logging import setup_logging


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="orchestrator")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ask", help="Ask a question")
    p.add_argument("--query", required=True)
    p.add_argument("--roles", required=True, help="Comma-separated roles")
    p.add_argument("--user-id", default="cli")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    setup_logging()
    _ = get_settings()

    if args.cmd == "ask":
        roles = [r.strip() for r in args.roles.split(",") if r.strip()]
        final = run_agent(args.query, roles, user_id=args.user_id)
        print("=" * 60)
        print("ANSWER:")
        print(final.get("answer", ""))
        print("=" * 60)
        print("Blocked:", final.get("blocked"), "|", final.get("blocked_reason"))
        print("Output blocked:", final.get("output_blocked"), "|", final.get("output_blocked_reason"))
        print("Citations:", final.get("used_chunk_ids"))
        print("Context size:", len(final.get("reranked_context", [])))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
