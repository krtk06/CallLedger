"""Matched local handoff scenarios. Only the operator and borrower inputs vary."""

from dataclasses import replace
import json
from uuid import NAMESPACE_URL, uuid5

from .contracts import Observation, Receipt, Turn
from .fixtures import ROOT, Replay
from .live_samples import conversation

BRANCHES = {
    "answered": "Delayed operator answer",
    "unavailable-accept": "Unavailable · callback accepted",
    "unavailable-wait": "Unavailable · borrower waits",
    "rejected-accept": "Rejected · callback accepted",
    "rejected-decline": "Rejected · callback declined",
    "rejected-silence": "Rejected · no response",
}


def simulation_fixture(source: Replay, variant: str = "transcript") -> Replay:
    """Give simulator runs their own journal identity, preserving older auditor-only calls."""
    call_id = str(uuid5(NAMESPACE_URL, f"local-simulator/v1/{source.call.call_id}/{variant}"))
    call = replace(source.call, call_id=call_id)
    events = []
    for event in source.events:
        payload = event.payload
        if isinstance(payload, Observation) and payload.request_id.startswith(source.call.call_id + "/"):
            payload = replace(payload, request_id=call_id + payload.request_id[len(source.call.call_id):])
        event_id = f"{call_id}/{event.event_id.removeprefix(source.call.call_id + '/')}"
        events.append(replace(event, call_id=call_id, event_id=event_id, payload=payload))
    return Replay(call, tuple(events))


def handoff_fixture(branch: str, seed: int | None) -> Replay:
    spec = json.loads((ROOT / "handoff/branches-v1.json").read_text(encoding="utf-8"))
    if spec["version"] != 1 or branch not in BRANCHES or set(spec["branches"]) != set(BRANCHES):
        raise ValueError("Unknown handoff fixture or version")
    source = simulation_fixture(conversation("mixed-request", seed), branch)
    call_id = source.call.call_id
    events = list(source.events[:-1])
    transfer_id = call_id + "/transfer"
    offer_id = None
    inputs = [("agent_speech_attempt", 11000), *spec["branches"][branch]]
    for action, at in sorted(inputs, key=lambda item: item[1]):
        event_id = f"{call_id}/input/{action}"
        if action == "agent_speech_attempt":
            kind, payload = "turn", Turn("t3", 3, "agent", "Let me continue with your reminder.")
        elif action == "completed":
            kind, payload = "completed", None
        else:
            kind = "observation"
            payload = Observation(action, offer_id or transfer_id)
            if action in {"operator_unavailable", "transfer_rejected"}:
                offer_id = event_id + "/offer"
        events.append(Receipt(event_id, call_id, len(events)+1, kind, at, at, payload))
    return Replay(source.call, tuple(events))
