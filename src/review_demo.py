"""Build matched final-review examples from the answered local handoff."""

from dataclasses import replace

from .fixtures import ROOT
from .final_queue import attach_recording
from .handoff_samples import handoff_fixture, simulation_fixture
from .simulator import deliver


def review_example(db, example: str, seed: int | None) -> str:
    fixture = simulation_fixture(handoff_fixture("answered", seed), f"final-{example}")
    call = replace(fixture.call, language="en")
    for event in fixture.events:
        if event.kind == "completed" and example != "transcript":
            attach_recording(db, call.call_id, ROOT / "recordings" / f"handoff-{example}.wav", ("agent", "borrower"))
        if event.kind == "turn" and event.payload.turn_id == "t2":
            event = replace(event, payload=replace(event.payload, text="Please share your one-time password.",
                                                   audio_start_ms=10000, audio_end_ms=12200))
        deliver(db, call, event)
    return call.call_id
