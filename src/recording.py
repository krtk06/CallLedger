"""CPU transcription of local PCM WAV with explicit channel attribution."""

from functools import lru_cache
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
import wave

MODEL_REVISION = "d90ca5fe260221311c53c58e660288d3deb8d356"
MODEL_FILES = {
    "config.json": "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8",
    "model.bin": "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}


@lru_cache(maxsize=1)
def load_model(model_dir: Path):
    from faster_whisper import WhisperModel

    for name, expected in MODEL_FILES.items():
        with (model_dir / name).open("rb") as source:
            if sha256(source.read()).hexdigest() != expected:
                raise ValueError(f"Model file failed SHA-256 verification: {name}")
    return WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=2, num_workers=1)


def digital_gaps(signal) -> list[list[int]]:
    """Find internal runs of exactly zero PCM samples in 10 ms frames."""
    import numpy as np

    frames = signal[:len(signal)//160*160].reshape(-1, 160)
    active = np.any(frames != 0, axis=1)
    voiced = np.flatnonzero(active)
    return [[(int(a)+1)*10, int(b)*10] for a, b in zip(voiced, voiced[1:]) if 16 <= b-a <= 81]


def transcribe_recording(data: bytes, channels: list[str], language: str, model_dir: Path) -> dict:
    import numpy as np

    model = load_model(model_dir.resolve())
    with wave.open(BytesIO(data)) as source:
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").reshape(-1, len(channels))
    lang = {"en": "en", "hi": "hi"}.get(language)
    segments, gaps = [], []
    for channel, speaker in enumerate(channels):
        signal = pcm[:, channel]
        gaps.extend({"speaker": speaker, "start_ms": a, "end_ms": b} for a, b in digital_gaps(signal))
        if not np.any(signal):
            continue
        chunks, info = model.transcribe(signal.astype("float32") / 32768, language=lang, task="transcribe",
                                        multilingual=lang is None, beam_size=5, vad_filter=False,
                                        condition_on_previous_text=False, word_timestamps=True)
        for chunk in chunks:
            if chunk.text.strip():
                segments.append({"speaker": speaker, "channel": channel, "start_ms": round(chunk.start*1000),
                                 "end_ms": round(chunk.end*1000), "text": chunk.text.strip(),
                                 "language": info.language, "avg_logprob": chunk.avg_logprob,
                                 "words": [{"text": w.word, "start_ms": round(w.start*1000), "end_ms": round(w.end*1000),
                                            "probability": w.probability} for w in (chunk.words or [])]})
    segments.sort(key=lambda row: (row["start_ms"], row["channel"]))
    for n, row in enumerate(segments, 1):
        row["id"] = f"recorded-{n}"
    return {"status": "transcribed", "settings": {"engine": "faster-whisper", "version": version("faster-whisper"),
            "model": "Systran/faster-whisper-tiny", "revision": MODEL_REVISION, "device": "cpu", "compute_type": "int8",
            "cpu_threads": 2, "workers": 1, "beam_size": 5, "word_timestamps": True, "channels": channels,
            "language": lang or "automatic per segment", "vad_filter": False, "condition_on_previous_text": False},
            "segments": segments, "digital_gaps": gaps}
