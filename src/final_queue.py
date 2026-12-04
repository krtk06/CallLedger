"""Durable call-end jobs, immutable report revisions, and local recording intake."""

from hashlib import sha256
from array import array
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
from time import time_ns
import wave

from .journaling import write_transaction

EVIDENCE_WAIT_MS = 500
MAX_WAV_BYTES = 32 * 1024 * 1024


def wall_ms() -> int:
    return time_ns() // 1_000_000


def queue_receipt(db: sqlite3.Connection, call_id: str, kind: str) -> None:
    if kind == "completed":
        now = wall_ms()
        db.execute("INSERT INTO final_jobs(call_id,completion_ms,ready_ms) VALUES (?,?,?) ON CONFLICT DO NOTHING",
                   (call_id, now, now + EVIDENCE_WAIT_MS))
    elif kind in {"loan", "verification", "observation"}:
        db.execute("UPDATE final_jobs SET requested=requested+1 WHERE call_id=?", (call_id,))


def attach_recording(db: sqlite3.Connection, call_id: str, path: Path, channels: tuple[str, ...]) -> str:
    with path.open("rb") as source:
        data = source.read(MAX_WAV_BYTES + 1)
    if len(data) > MAX_WAV_BYTES:
        raise ValueError("Recording exceeds the 32 MiB limit")
    try:
        with wave.open(BytesIO(data)) as stream:
            count = stream.getnchannels()
            if stream.getsampwidth() != 2 or stream.getframerate() != 16000 or not stream.getnframes():
                raise ValueError("Expected nonempty 16 kHz PCM16 WAV")
            if len(stream.readframes(stream.getnframes())) != stream.getnframes() * count * 2:
                raise ValueError("Recording has incomplete PCM frames")
    except (wave.Error, EOFError) as error:
        raise ValueError("Invalid PCM WAV recording") from error
    if (count == 2 and set(channels) != {"agent", "borrower"}) or (
            count == 1 and channels != ("unknown",)) or count not in {1, 2}:
        raise ValueError("Declare agent and borrower channel order for stereo, or unknown for mono")
    if len(channels) != count:
        raise ValueError("Channel mapping length disagrees with the recording")
    digest = sha256(data).hexdigest()
    mapping = json.dumps(channels)
    with write_transaction(db):
        existing = db.execute("SELECT digest,channels FROM recordings WHERE call_id=?", (call_id,)).fetchone()
        if existing is not None:
            if existing != (digest, mapping):
                raise ValueError("A different recording is already registered for this call")
        else:
            db.execute("INSERT INTO recordings VALUES (?,?,?,?,?)", (call_id, digest, path.name, mapping, data))
            db.execute("UPDATE final_jobs SET requested=requested+1 WHERE call_id=?", (call_id,))
    return digest


def playback_mix(data: bytes) -> bytes:
    """Center the playback while retaining the original channels for review."""
    with wave.open(BytesIO(data)) as source:
        if source.getnchannels() == 1:
            return data
        samples = array("h")
        samples.frombytes(source.readframes(source.getnframes()))
        sample_rate = source.getframerate()
    if sys.byteorder != "little":
        samples.byteswap()
    mixed = array("h", (max(-32768, min(32767, left + right))
                        for left, right in zip(samples[::2], samples[1::2], strict=True)))
    if sys.byteorder != "little":
        mixed.byteswap()
    output = BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, sample_rate, len(mixed), "NONE", "not compressed"))
        wav.writeframes(mixed.tobytes())
    return output.getvalue()


def final_document(db: sqlite3.Connection, call_id: str, revision: int | None = None) -> dict | None:
    job = db.execute("SELECT requested,published FROM final_jobs WHERE call_id=?", (call_id,)).fetchone()
    if job is None:
        return None
    if revision is None:
        row = db.execute("SELECT body FROM final_reports WHERE call_id=? ORDER BY revision DESC LIMIT 1",
                         (call_id,)).fetchone()
    else:
        row = db.execute("SELECT body FROM final_reports WHERE call_id=? AND revision=?", (call_id, revision)).fetchone()
    if row is None:
        return {"call_id": call_id, "status": "pending"} if revision is None else None
    report = json.loads(row[0])
    if revision is None:
        report["reassessment_pending"] = job[0] > job[1]
        report["revisions"] = [n for n, in db.execute(
            "SELECT revision FROM final_reports WHERE call_id=? ORDER BY revision", (call_id,))]
    return report
