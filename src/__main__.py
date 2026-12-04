"""Run with python -m src from the checkout."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import webbrowser

from .measurements import benchmark, evaluate, replay
from .reviewer import server


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Replay and review a synthetic reminder call.")
    parser.add_argument("mode", nargs="?", default="demo", choices=("demo", "evaluate", "benchmark"))
    parser.add_argument("--seed", type=int, help="reproducible call identity (fixture default: 42)")
    parser.add_argument("--db", type=Path, default=Path(".audit/demo.sqlite3"), help="demo journal")
    parser.add_argument("--port", type=int, default=8765, help="demo HTTP port (0 selects a free port)")
    parser.add_argument("--no-browser", action="store_true", help="print the demo URL without opening it")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    try:
        if args.mode == "evaluate":
            result = evaluate(args.seed)
            print(json.dumps(result))
            return 0 if result["passed"] else 1
        if args.mode == "benchmark":
            print(json.dumps(benchmark(args.seed)))
            return 0
        report = replay(args.db, args.seed)
        with server(args.db, report.call_id, args.port) as http:
            url = f"http://127.0.0.1:{http.server_port}/reports/{report.call_id}"
            print(url, flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            http.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"Audit failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
