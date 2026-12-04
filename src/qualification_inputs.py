"""Build replay inputs from the sealed conversations and canonical recordings."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import wave

from .contracts import Call, LoanFact, Receipt, Turn, Verification
from .final_queue import attach_recording
from .fixtures import ROOT, Replay
from .ingestion import accept
from .live import RULE_VERSION

SAMPLE_RATE = 16000
CONDITIONS = ("clean", "noise", "overlap", "dropout")
LANGUAGES = ("en", "hi", "mixed")


def qualification_manifests() -> tuple[dict, dict, dict, dict]:
    paths = ("heldout/conversations-v1.json", "evaluator/heldout-v1.json", "evaluator/heldout-recordings-v1.json")
    raw = {name: (ROOT / name).read_bytes().replace(b"\r\n", b"\n") for name in paths}
    inputs, labels, layouts = (json.loads(raw[path]) for path in paths)
    if (inputs["version"], labels["version"], layouts["version"]) != (1, 1, 1):
        raise ValueError("Unsupported held-out fixture version")
    if (inputs["seed"] != labels["seed"] or tuple(labels["conditions"]) != CONDITIONS
            or layouts["sample_rate"] != SAMPLE_RATE or set(inputs["bases"]) != set(labels["cases"])
            or set(inputs["bases"]) != set(layouts["bases"])):
        raise ValueError("Held-out fixture inventories disagree")
    return inputs, labels, layouts, {name: sha256(data).hexdigest() for name, data in raw.items()}


def recording_variant(layout: dict, spec: dict, condition: str, noise_seed: int, noise_peak: int):
    """Return PCM WAV, physical channel mapping and evaluator-only degradation spans."""
    path = ROOT / "heldout" / layout["clean_file"]
    original = path.read_bytes()
    if sha256(original).hexdigest() != layout["sha256"]:
        raise ValueError(f"Clean fixture hash changed: {path.name}")
    if condition == "clean":
        return original, ("agent", "borrower"), []

    import numpy as np

    with wave.open(BytesIO(original)) as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (2, 2, SAMPLE_RATE):
            raise ValueError("Expected the canonical stereo PCM format")
        data = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").reshape(-1, 2).astype("int32")
    channels = ("agent", "borrower")
    if condition == "noise":
        rng = np.random.Generator(np.random.PCG64(noise_seed))
        data += rng.integers(-noise_peak, noise_peak+1, size=data.shape, dtype=np.int32)
        spans = [{"start_ms": 0, "end_ms": len(data)*1000//SAMPLE_RATE, "peak_pcm": noise_peak}]
    elif condition == "dropout":
        drop = layout["dropout"]
        start, end, channel = drop["start_sample"], drop["end_sample"], drop["channel"]
        data[start:end, channel] = 0
        spans = [{"start_ms": start*1000//SAMPLE_RATE, "end_ms": (end*1000+SAMPLE_RATE-1)//SAMPLE_RATE,
                  "channel": channel, **spec["degradations"]["dropout"]}]
    elif condition == "overlap":
        overlap = spec["degradations"]["overlap"]
        moved = layout["turns"][overlap["move"]]
        target = layout["turns"][overlap["over"]]
        channel = moved["channel"]
        speech = data[moved["start_sample"]:moved["end_sample"], channel].copy()
        data[moved["start_sample"]:moved["end_sample"], channel] = 0
        start = target["start_sample"] + overlap["offset_ms"]*SAMPLE_RATE//1000
        end = min(start + len(speech), len(data))
        data[start:end, channel] += speech[:end-start]
        spans = [{"start_ms": start*1000//SAMPLE_RATE, "end_ms": min(end, target["end_sample"])*1000//SAMPLE_RATE,
                  **overlap}]
        if overlap["layout"] == "mono-unknown":
            data = (data[:,0] + data[:,1]) // 2
            channels = ("unknown",)
    else:
        raise ValueError(f"Unknown recording condition: {condition}")
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((len(channels), 2, SAMPLE_RATE, len(data), "NONE", "not compressed"))
        wav.writeframes(np.clip(data, -32768, 32767).astype("<i2").tobytes())
    return output.getvalue(), channels, spans


def qualification_replay(inputs: dict, identity: str, condition: str) -> Replay:
    sample = inputs["bases"][identity]
    call_id = str(uuid5(NAMESPACE_URL, f"yubi/heldout-v1/{inputs['seed']}/{identity}/{condition}/{RULE_VERSION}"))
    call = Call(call_id, identity, sample["language"], "heldout-synthetic-v1", RULE_VERSION, inputs["started_utc"],
                inputs["loan"]["loan_id"], inputs["loan"]["installment_id"])
    verify_at = {"before": 1500, "after": 10200}[sample["verification"]]
    slots = [(0, "installment", "loan", LoanFact(**inputs["loan"])),
             (verify_at, "verification", "verification", Verification(True, verify_at, "synthetic/held-out-ivr", True))]
    for n, (at, turn) in enumerate(zip(inputs["turn_offsets_ms"], sample["turns"], strict=True), 1):
        speaker, text, *_ = turn
        slots.append((at, f"t{n}", "turn", Turn(f"t{n}", n, speaker, text)))
    ordered = sorted(slots, key=lambda slot: slot[0])
    events = [Receipt(f"{call_id}/{suffix}", call_id, sequence, kind, at, at, payload)
              for sequence, (at, suffix, kind, payload) in enumerate(ordered, 1)]
    events.append(Receipt(f"{call_id}/end", call_id, len(events)+1, "completed", 24000, 24000, None))
    return Replay(call, tuple(events))


def replay_qualification(db, inputs: dict, identity: str, condition: str, audio: tuple[bytes, tuple[str, ...]] | None,
                         audio_dir: Path) -> str:
    replay = qualification_replay(inputs, identity, condition)
    call_id = replay.call.call_id
    for event in replay.events[:-1]:
        accept(db, replay.call, event)
    if audio:
        path = audio_dir / f"{call_id}.wav"
        path.write_bytes(audio[0])
        attach_recording(db, call_id, path, audio[1])
    accept(db, replay.call, replay.events[-1])
    return call_id
