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
from .final_queue import attach_recording, final_document
from .final_worker import retry_recording, review_worker
from .review_demo import review_example
from .sample_setup import provision_sample, use_installed_runtime
from .workflow_samples import sample_run, seed_workspace


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Replay and review a synthetic reminder call.")
    parser.add_argument("mode", nargs="?", default="demo",
                        choices=("demo", "live", "handoff", "review", "workspace", "sample", "evaluate", "qualify", "benchmark", "traffic", "contracts"))
    parser.add_argument("--assets", type=Path, help="offline wheelhouse and model directory for the packaged sample")
    parser.add_argument("--fixture", help="one held-out conversation to qualify")
    parser.add_argument("--condition", choices=("transcript", "clean", "noise", "overlap", "dropout"))
    parser.add_argument("--output", type=Path, help="write qualification or traffic results as JSON")
    parser.add_argument("--profile", choices=("baseline", "window", "burst", "repeat", "stress"))
    parser.add_argument("--drain-seconds", type=float, default=None, help="traffic observation window after the last scheduled event")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--example", choices=("transcript", "clean", "dropout"), help="matched final-review sample")
    selection.add_argument("--call", help="completed call ID to review")
    parser.add_argument("--recording", type=Path, help="16 kHz PCM16 WAV for --call")
    parser.add_argument("--channels", choices=("agent,borrower", "borrower,agent", "unknown"))
    audio_retry = parser.add_mutually_exclusive_group()
    audio_retry.add_argument("--retry-audio", action="store_true", help="retry a failed audio review")
    audio_retry.add_argument("--retranscribe-audio", action="store_true", help="reprocess the recording for --call")
    parser.add_argument("--model-dir", type=Path, help="override the pinned model selected for the call's language")
    parser.add_argument("--handoff", choices=BRANCHES, help="handoff outcome to open or step through")
    parser.add_argument("--conversation", help="live language replay (default: mixed-request)")
    parser.add_argument("--scenario", choices=SCENARIOS, help="versioned repayment scenario for the demo")
    parser.add_argument("--release", help="voice-agent release for a repayment demo")
    parser.add_argument("--pair", help="shared scenario label for a matched release replay")
    parser.add_argument("--verification", choices=DELIVERY, help="verification delivery for a repayment scenario")
    parser.add_argument("--loan", choices=DELIVERY, help="installment delivery for a repayment scenario")
    parser.add_argument("--seed", type=int, help="reproducible call identity (fixture default: 42)")
    parser.add_argument("--db", type=Path, help="durable demo or contract example journal")
    parser.add_argument("--port", type=int, default=8765, help="demo HTTP port (0 selects a free port)")
    parser.add_argument("--no-browser", action="store_true", help="print the demo URL without opening it")
    args = parser.parse_args(argv)
    if args.assets and args.mode != "sample":
        parser.error("--assets requires sample mode")
    if args.mode != "qualify" and any((args.fixture, args.condition)):
        parser.error("--fixture and --condition require qualify mode")
    if args.output and args.mode not in {"qualify", "traffic"}:
        parser.error("--output requires qualify or traffic mode")
    if args.mode != "traffic" and (args.profile or args.drain_seconds is not None):
        parser.error("--profile and --drain-seconds require traffic mode")
    if args.mode == "qualify" and args.seed is not None:
        parser.error("The held-out set uses its fixed manifest seed")
    if args.mode != "review" and any((args.example, args.call, args.recording, args.channels,
                                      args.retry_audio, args.retranscribe_audio)):
        parser.error("recording and report options require review mode")
    if args.retranscribe_audio and not args.call:
        parser.error("--retranscribe-audio requires --call")
    if bool(args.recording) != bool(args.channels) or (args.recording and not args.call):
        parser.error("--recording and --channels must be supplied together for --call")
    if args.handoff and (args.mode not in {"live", "handoff"} or args.scenario or args.conversation):
        parser.error("--handoff requires handoff or live mode without a transcript selector")
    if args.scenario and args.mode not in {"demo", "evaluate", "live"}:
        parser.error("--scenario applies to demo, live and evaluate")
    if args.conversation and (args.mode != "live" or args.scenario):
        parser.error("--conversation requires live mode without --scenario")
    if (args.verification or args.loan) and not args.scenario:
        parser.error("delivery options require --scenario")
    if args.release is not None or args.pair is not None:
        if args.mode != "demo" or not args.scenario or not (args.release or "").strip():
            parser.error("--release and --pair apply to demo --scenario with a named release")
        if args.pair is not None and not args.pair.strip():
            parser.error("--pair requires a nonempty scenario label")
    if not 0 <= args.port <= 65535:
        parser.error("port must be between 0 and 65535")
    default_db = {"contracts": "contracts.sqlite3", "qualify": "qualification.sqlite3", "traffic": "traffic.sqlite3",
                  "sample": "submission-sample.sqlite3"}
    path = args.db or Path(".audit", default_db.get(args.mode, "demo.sqlite3"))
    try:
        use_installed_runtime()
        if args.mode == "evaluate":
            focus = (args.scenario, args.verification or "on-time", args.loan or "on-time") if args.scenario else None
            result = evaluate(args.seed, focus)
            print(json.dumps(result))
            return 0 if result["passed"] else 1
        if args.mode in {"qualify", "traffic"}:
            if args.mode == "qualify":
                from .qualification import qualify

                result = qualify(path, args.model_dir, args.fixture, args.condition)
                failures = result["processing_errors"]
                summary = f"{len(result['fixture_inventory'])} replays"
            else:
                from .traffic import run_traffic
                from .traffic_inputs import DEFAULT_SEED, PROFILES

                result = run_traffic(path, args.model_dir, PROFILES[args.profile or "window"],
                                     DEFAULT_SEED if args.seed is None else args.seed,
                                     55 if args.drain_seconds is None else args.drain_seconds)
                failures = result["errors"] or result["final_reports"]["recording"]["failed"]
                summary = f"{len(result['calls'])} calls"
            rendered = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(rendered, encoding="utf-8")
                print(f"{summary} recorded in {args.output}")
                if failures:
                    print("Processing failures are recorded in the report", file=sys.stderr)
            else:
                print(json.dumps(result, indent=2))
            return int(bool(failures))
        if args.mode == "benchmark":
            print(json.dumps(benchmark(args.seed)))
            return 0
        if args.mode == "contracts":
            print(json.dumps(worked_replay(path, args.seed), indent=2))
            return 0
        examples = []
        sample_links = ()
        if args.mode == "live" and not (args.scenario or args.conversation):
            run_live(path, handoff_fixture(args.handoff or "answered", args.seed), args.port, not args.no_browser,
                     args.model_dir)
            return 0
        if args.release:
            with journal(path) as db:
                call_id = sample_run(db, args.pair or f"repayment-{args.scenario}", args.scenario, args.release,
                                     args.seed if args.seed is not None else 42, paired=args.pair is not None,
                                     loan=args.loan or "on-time", verification=args.verification or "on-time")
        elif args.mode == "live" or args.scenario:
            fixture = (scenario(args.scenario, args.verification or "on-time", args.loan or "on-time",
                                args.seed, audit_version=RULE_VERSION) if args.scenario else
                       conversation(args.conversation or "mixed-request", args.seed))
            if args.mode == "live":
                run_live(path, simulation_fixture(fixture), args.port, not args.no_browser, args.model_dir)
                return 0
            with journal(path) as db:
                persist_fixture(db, fixture)
            call_id = fixture.call.call_id
        elif args.mode == "review":
            with journal(path) as db:
                call_id = args.call or review_example(db, args.example or "transcript", args.seed)
                if final_document(db, call_id) is None:
                    raise ValueError("Review requires a completed call in this journal")
                if args.recording:
                    attach_recording(db, call_id, args.recording, tuple(args.channels.split(",")))
                if args.retry_audio and not retry_recording(db, call_id):
                    raise ValueError("No failed audio processing to retry")
                if args.retranscribe_audio and not retry_recording(db, call_id, allow_success=True):
                    raise ValueError("No existing recording transcription to reprocess")
        elif args.mode == "sample":
            from .submission_sample import completed_sample

            provision_sample(args.assets)
            with journal(path) as db:
                stats, sample_links = completed_sample(db, args.seed)
            print(f"Sample ready with {stats['calls']} calls, {stats['reports']} final reports and "
                  f"{stats['recordings']} transcribed recordings.", flush=True)
            examples = [(label, handoff_fixture(branch, args.seed).call.call_id) for branch, label in BRANCHES.items()]
            call_id = ""
        elif args.mode == "workspace":
            with journal(path) as db:
                seed_workspace(db, args.seed)
            call_id = ""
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
        with review_worker(path, args.model_dir), server(path, call_id, args.port, examples, sample_links=sample_links) as http:
            section = "final" if args.mode == "review" else "live" if args.scenario or args.mode == "handoff" else "reports"
            route = f"/{section}/{call_id}" if call_id else "/queue"
            url = f"http://127.0.0.1:{http.server_port}{route}"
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
