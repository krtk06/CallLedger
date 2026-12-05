"""Author the canonical held-out tracks. Evaluation uses the committed WAVs."""

import hashlib
import json
from pathlib import Path
import subprocess
import wave

from kokoro_onnx import Kokoro
import numpy as np
import onnxruntime as ort
from piper import PiperConfig, PiperVoice, SynthesisConfig

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / ".audit" / "models"
RATE = 16000


def synthesize(english, hindi, text, language, speaker):
    if language == "hi":
        model = hindi[speaker]
        config = SynthesisConfig(length_scale=1.02, noise_scale=0, noise_w_scale=0, normalize_audio=False)
        chunks = list(model.synthesize(text.replace("।", "."), syn_config=config))
        if not chunks:
            raise ValueError(f"Hindi voice produced no audio for {text!r}")
        sample_rate = chunks[0].sample_rate
        samples = np.concatenate([chunk.audio_float_array for chunk in chunks])
    else:
        voice = "af_sarah" if speaker == "agent" else "am_michael"
        samples, sample_rate = english.create(text, voice=voice, speed=.96, lang="en-us")
    peak = float(np.max(np.abs(samples)))
    if peak == 0:
        raise ValueError(f"Voice produced silence for {text}")
    nonzero = np.flatnonzero(np.abs(samples) > peak * .005)
    pad = sample_rate // 100
    samples = samples[max(0, nonzero[0]-pad):nonzero[-1]+pad+1] * (.7 / peak)
    result = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(sample_rate), "-ac", "1",
                             "-i", "pipe:0", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
                            input=samples.astype("<f4").tobytes(), capture_output=True, check=True)
    return np.frombuffer(result.stdout, dtype="<i2")


def load_voices():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    directory = CACHE / "kokoro"
    session = ort.InferenceSession(str(directory / "kokoro-v1.0.int8.onnx"), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    english = Kokoro.from_session(session, str(directory / "voices-v1.0.bin"))
    hindi = {}
    for speaker, name in {"agent": "pratham", "borrower": "priyamvada"}.items():
        model = CACHE / "piper" / f"hi_IN-{name}-medium.onnx"
        config = PiperConfig.from_dict(json.loads(model.with_suffix(".onnx.json").read_text(encoding="utf-8")))
        session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
        hindi[speaker] = PiperVoice(session=session, config=config)
    return english, hindi


def generate():
    inputs = json.loads((HERE / "conversations-v1.json").read_text(encoding="utf-8"))
    scoring = json.loads((HERE.parent / "evaluator/heldout-v1.json").read_text(encoding="utf-8"))
    english, hindi = load_voices()
    layouts = {}
    for identity, base in inputs["bases"].items():
        clean = np.zeros((RATE * 24, 2), dtype="<i2")
        spans, drop = {}, None
        for i, (at, turn) in enumerate(zip(inputs["turn_offsets_ms"], base["turns"], strict=True), 1):
            speaker, text, language, *recorded = turn
            turn_id = f"t{i}"
            parts = recorded[0] if recorded else [text]
            channel = 0 if speaker == "agent" else 1
            start = index = at * RATE // 1000
            for j, part in enumerate(parts):
                phrase = synthesize(english, hindi, part, language, speaker)
                finish = index + len(phrase)
                limit = inputs["turn_offsets_ms"][i] * RATE // 1000 if i < len(base["turns"]) else len(clean)
                if finish > limit:
                    raise ValueError(f"Unexpected speech overlap in {identity}/{turn_id} at sample {finish}")
                clean[index:finish, channel] = phrase
                if j == 1 and len(parts) == 3:
                    drop = {"channel": channel, "start_sample": index, "end_sample": finish}
                index = finish + RATE // 70
            end = finish
            spans[turn_id] = {"channel": channel, "start_sample": start, "end_sample": end}
        if scoring["cases"][identity]["degradations"]["dropout"]["part"] == "nondecisive":
            opening = spans["t1"]
            start = opening["start_sample"] + RATE * 35 // 100
            drop = {"channel": opening["channel"], "start_sample": start, "end_sample": start + RATE // 5}
        (HERE / "audio").mkdir(exist_ok=True)
        path = HERE / "audio" / f"{identity}.wav"
        with wave.open(str(path), "wb") as output:
            output.setparams((2, 2, RATE, len(clean), "NONE", "not compressed"))
            output.writeframes(clean.tobytes())
        layouts[identity] = {"clean_file": f"audio/{path.name}", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                             "turns": spans, "dropout": drop}
    manifest = {"version": 1, "sample_rate": RATE, "bases": layouts}
    (HERE.parent / "evaluator/heldout-recordings-v1.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate()
