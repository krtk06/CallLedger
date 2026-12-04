"""CPU transcription of local PCM WAV with explicit channel attribution."""

from functools import lru_cache
from hashlib import file_digest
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
HINDI_MODEL = "daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8"
HINDI_REVISION = "a8ffc1367991f55519533c4f83f5bc383a7a35a4"
HINDI_FILES = {
    "model.int8.onnx": "00da0b531b40ca5e85047d228be4737d3d2b2a7c3b02cb47b43c74a512a7db3e",
    "tokens.txt": "152e58dc9469feb8f74fb006245616ad7cd91b3f7a5ace72ec53f970db10c981",
}
TINY_MODEL_DIR = Path(".audit/models/whisper-tiny")
HINDI_MODEL_DIR = Path(".audit/models/indicconformer-hi")


def verify_model_files(directory: Path, files: dict) -> None:
    for name, expected in files.items():
        with (directory / name).open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError(f"Model file failed SHA-256 verification: {name}")


@lru_cache(maxsize=1)
def load_model(model_dir: Path):
    from faster_whisper import WhisperModel

    verify_model_files(model_dir, MODEL_FILES)
    return WhisperModel(str(model_dir), device="cpu", compute_type="int8", cpu_threads=2, num_workers=1)


@lru_cache(maxsize=1)
def load_hindi_model(model_dir: Path):
    from sherpa_onnx import OfflineRecognizer

    verify_model_files(model_dir, HINDI_FILES)
    return OfflineRecognizer.from_nemo_ctc(model=str(model_dir / "model.int8.onnx"),
                                          tokens=str(model_dir / "tokens.txt"), num_threads=2)


def hindi_segments(model, waveform) -> list[dict]:
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(min_silence_duration_ms=900, speech_pad_ms=260, max_speech_duration_s=25)
    segments = []
    for span in get_speech_timestamps(waveform, options):
        start, end = span["start"], span["end"]
        stream = model.create_stream()
        stream.accept_waveform(16000, waveform[start:end])
        model.decode_stream(stream)
        result = stream.result
        text = result.text.strip()
        if text:
            onset = result.timestamps[0]*1000 if result.timestamps else 0
            segments.append({"start_ms": round(start/16+onset), "end_ms": round(end/16), "text": text,
                             "language": "hi", "avg_logprob": None, "words": []})
    return segments


def whisper_segments(model, waveform, lang: str | None) -> list[dict]:
    chunks, info = model.transcribe(waveform, language=lang, task="transcribe", multilingual=lang is None,
                                    beam_size=5, vad_filter=False, condition_on_previous_text=False,
                                    word_timestamps=True)
    return [{"start_ms": round(chunk.start*1000), "end_ms": round(chunk.end*1000),
             "text": chunk.text.strip(), "language": info.language, "avg_logprob": chunk.avg_logprob,
             "words": [{"text": w.word, "start_ms": round(w.start*1000), "end_ms": round(w.end*1000),
                        "probability": w.probability} for w in (chunk.words or [])]}
            for chunk in chunks if chunk.text.strip()]


def digital_gaps(signal) -> list[list[int]]:
    """Find internal runs of exactly zero PCM samples in 10 ms frames."""
    import numpy as np

    frames = signal[:len(signal)//160*160].reshape(-1, 160)
    active = np.any(frames != 0, axis=1)
    voiced = np.flatnonzero(active)
    return [[(int(a)+1)*10, int(b)*10] for a, b in zip(voiced, voiced[1:]) if 16 <= b-a <= 81]


def transcribe_recording(data: bytes, channels: list[str], language: str, model_dir: Path | None) -> dict:
    import numpy as np

    use_hindi = language == "hi" and model_dir is None
    lang = {"en": "en", "hi": "hi"}.get(language)
    if use_hindi:
        model = load_hindi_model(HINDI_MODEL_DIR.resolve())
        settings = {"engine": "sherpa-onnx", "version": version("sherpa-onnx"), "model": HINDI_MODEL,
                    "revision": HINDI_REVISION, "word_timestamps": False, "vad_filter": True}
    else:
        model = load_model((model_dir or TINY_MODEL_DIR).resolve())
        settings = {"engine": "faster-whisper", "version": version("faster-whisper"),
                    "model": "Systran/faster-whisper-tiny", "revision": MODEL_REVISION,
                    "beam_size": 5, "word_timestamps": True, "vad_filter": False, "condition_on_previous_text": False}
    with wave.open(BytesIO(data)) as source:
        pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").reshape(-1, len(channels))
    segments, gaps = [], []
    for channel, speaker in enumerate(channels):
        signal = pcm[:, channel]
        gaps.extend({"speaker": speaker, "start_ms": a, "end_ms": b} for a, b in digital_gaps(signal))
        if not np.any(signal):
            continue
        waveform = signal.astype("float32") / 32768
        recognized = hindi_segments(model, waveform) if use_hindi else whisper_segments(model, waveform, lang)
        segments.extend(dict(segment, speaker=speaker, channel=channel) for segment in recognized)
    segments.sort(key=lambda row: (row["start_ms"], row["channel"]))
    for n, row in enumerate(segments, 1):
        row["id"] = f"recorded-{n}"
    settings.update(device="cpu", compute_type="int8", cpu_threads=2, workers=1, channels=channels,
                    language=lang or "automatic per segment")
    return {"status": "transcribed", "settings": settings, "segments": segments, "digital_gaps": gaps}
