"""Run with python -m src from the checkout."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys
import webbrowser

from .measurements import benchmark, evaluate, replay
from .contract_replay import persist_fixture, worked_replay
from .fixtures import DELIVERY, SCENARIOS, scenario
from .storage import journal
from .reviewer import server
from .live import RULE_VERSION
from .live_samples import conversation
from .playback import run_live
from .handoff_samples import BRANCHES, handoff_fixture, simulation_fixture
from .simulator import deliver


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Replay and review a synthetic reminder call.")
    parser.add_argument("mode", nargs="?", default="demo", choices=("demo", "live", "handoff", "evaluate", "benchmark", "contracts"))
    parser.add_argument("--handoff", choices=BRANCHES, help="handoff outcome to open or step through")
    parser.add_argument("--conversation", help="live language replay (default: mixed-request)")
    parser.add_argument("--scenario", choices=SCENARIOS, help="versioned repayment scenario for the demo")
    parser.add_argument("--verification", choices=DELIVERY, help="verification delivery for a repayment scenario")
    parser.add_argument("--loan", choices=DELIVERY, help="installment delivery for a repayment scenario")
    parser.add_argument("--seed", type=int, help="reproducible call identity (fixture default: 42)")
    parser.add_argument("--db", type=Path, help="durable demo or contract example journal")
    parser.add_argument("--port", type=int, default=8765, help="demo HTTP port (0 selects a free port)")
    parser.add_argument("--no-browser", action="store_true", help="print the demo URL without opening it")
    args = parser.parse_args(argv)
    if args.handoff and (args.mode not in {"live", "handoff"} or args.scenario or args.conversation):
        parser.error("--handoff requires handoff or live mode without a transcript selector")
    if args.scenario and args.mode not in {"demo", "evaluate", "live"}:
        parser.error("--scenario applies to demo, live and evaluate")
    if args.conversation and (args.mode != "live" or args.scenario):
        parser.error("--conversation requires live mode without --scenario")
    if (args.verification or args.loan) and not args.scenario:
        parser.error("delivery options require --scenario")
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    path = args.db or Path(".audit", "contracts.sqlite3" if args.mode == "contracts" else "demo.sqlite3")
    try:
        if args.mode == "evaluate":
            focus = (args.scenario, args.verification or "on-time", args.loan or "on-time") if args.scenario else None
            result = evaluate(args.seed, focus)
            print(json.dumps(result))
            return 0 if result["passed"] else 1
        if args.mode == "benchmark":
            print(json.dumps(benchmark(args.seed)))
            return 0
        if args.mode == "contracts":
            print(json.dumps(worked_replay(path, args.seed), indent=2))
            return 0
        examples = []
        if args.mode == "live" and not (args.scenario or args.conversation):
            run_live(path, handoff_fixture(args.handoff or "answered", args.seed), args.port, not args.no_browser)
            return 0
        if args.mode == "live" or args.scenario:
            fixture = (scenario(args.scenario, args.verification or "on-time", args.loan or "on-time",
                                args.seed, audit_version=RULE_VERSION) if args.scenario else
                       conversation(args.conversation or "mixed-request", args.seed))
            if args.mode == "live":
                run_live(path, simulation_fixture(fixture), args.port, not args.no_browser)
                return 0
            with journal(path) as db:
                persist_fixture(db, fixture)
            call_id = fixture.call.call_id
        else:
            with journal(path) as db:
                for branch, label in BRANCHES.items():
                    sample = handoff_fixture(branch, args.seed)
                    for event in sample.events:
                        deliver(db, sample.call, event)
                    examples.append((label, sample.call.call_id))
            if args.mode == "handoff":
                call_id = dict(examples)[BRANCHES[args.handoff or "answered"]]
            else:
                call_id = replay(path, args.seed).call_id
        with server(path, call_id, args.port, examples) as http:
            section = "live" if args.scenario or args.mode == "handoff" else "reports"
            url = f"http://127.0.0.1:{http.server_port}/{section}/{call_id}"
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
