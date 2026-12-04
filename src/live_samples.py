"""Development conversations delivered to the live auditor one receipt at a time."""

from dataclasses import replace
import json
from uuid import NAMESPACE_URL, uuid5

from .contracts import Receipt, Turn, Verification
from .fixtures import ROOT, Replay, scenario
from .live import RULE_VERSION


def conversation(name: str, seed: int | None) -> Replay:
    specs = json.loads((ROOT / "live/conversations-v1.json").read_text(encoding="utf-8"))
    if name not in specs:
        raise ValueError(f"Unknown live conversation {name}")
    spec = specs[name]
    template = scenario("a", "absent", "on-time", seed)
    call_id = str(uuid5(NAMESPACE_URL, f"live/{RULE_VERSION}/{name}/{42 if seed is None else seed}"))
    call = replace(template.call, call_id=call_id, scenario=name, language=spec["language"], audit_version=RULE_VERSION)
    slots = []
    if spec.get("loan"):
        loan = next(e for e in template.events if e.kind == "loan")
        slots.append(("installment", "loan", 0, loan.payload))
        effective = spec["success_ms"]
        slots.append(("verification", "verification", effective, Verification(True, effective, "synthetic/ivr", True)))
    for n, (speaker, text) in enumerate(spec["turns"], 1):
        slots.append((f"t{n}", "turn", 5000*n, Turn(f"t{n}", n, speaker, text)))
    slots.sort(key=lambda slot: slot[2])
    slots.append(("end", "completed", slots[-1][2] + 1000, None))
    return Replay(call, tuple(Receipt(f"{call_id}/{suffix}", call_id, seq, kind, at, at, payload)
                              for seq, (suffix, kind, at, payload) in enumerate(slots, 1)))
