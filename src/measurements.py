"""Entry-point workflows for the current sample and its bounded measurements."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .final_review import Report, report_for
from .ingestion import receive
from .simulation import sample
from .storage import history, journal


def replay(path: Path, seed: int | None) -> Report:
    call_id, events = sample(seed)
    with journal(path) as db:
        for sequence, event in enumerate(events, 1):
            receive(db, call_id, sequence, event)
        report = report_for(db, call_id)
        if report is None:
            raise ValueError("Sample ended without a completed report")
        return report


def evaluate(seed: int | None, focus: tuple[str, str, str] | None = None) -> dict:
    call_id, expected = sample(seed)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "evaluation.sqlite3"
        first = replay(path, seed)
        second = replay(path, seed)
        with journal(path) as db:
            matches = history(db, call_id) == expected
            from .evaluation import check_matrix
            from .live_evaluation import evaluate_live
            from .handoff_evaluation import evaluate_handoffs

            matrix = check_matrix(db, seed, focus)
            live = evaluate_live(db, seed)
            handoffs = evaluate_handoffs(db, seed)
    return {"scope": "fixture, live audit and handoff acceptance", "call_id": call_id, "events": len(expected),
            "fixture_checks": matrix, "live_checks": live, "handoff_checks": handoffs,
            "passed": handoffs["passed"] and live["passed"] and matrix["passed"] and matches and first == second and second.call_id == call_id
            and second.turns == expected[:-1] and second.duration_ms == expected[-1].at_ms}


def benchmark(seed: int | None) -> dict:
    with TemporaryDirectory() as directory:
        start = perf_counter()
        report = replay(Path(directory) / "benchmark.sqlite3", seed)
        elapsed_ms = (perf_counter() - start) * 1000
    return {"scope": "one fresh transcript replay through report assembly",
            "call_id": report.call_id, "calls": 1, "turns": len(report.turns),
            "elapsed_ms": round(elapsed_ms, 3)}
