"""Regenerate the matched reviewer recordings with Kokoro ONNX 0.6.0 and FFmpeg."""

from pathlib import Path
import subprocess
import wave

from kokoro_onnx import Kokoro
import numpy as np
import onnxruntime as ort

RATE = 16000
HERE = Path(__file__).resolve().parent
MODEL = HERE.parents[1] / ".audit/models/kokoro"


def synthesize(model, text):
    audio, source_rate = model.create(text, voice="af_sarah", speed=.95, lang="en-us")
    # Use a consistent spoken peak and band-limited resampling for the WAV fixtures.
    audio = (audio * (.84 / np.max(np.abs(audio)))).astype("<f4")
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "f32le", "-ar", str(source_rate), "-ac", "1",
         "-i", "pipe:0", "-ar", str(RATE), "-f", "s16le", "pipe:1"],
        input=audio.tobytes(), capture_output=True, check=True,
    )
    return np.frombuffer(result.stdout, dtype="<i2")


def generate():
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(MODEL / "kokoro-v1.0.int8.onnx"), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    model = Kokoro.from_session(session, str(MODEL / "voices-v1.0.bin"))
    stereo = np.zeros((RATE * 13, 2), dtype="<i2")
    for start, text in [(5, "Which code did you receive?"), (10, "Please never share your one-time password.")]:
        speech = synthesize(model, text)
        stereo[start * RATE : start * RATE + len(speech), 0] = speech
    for label in ("clean", "dropout"):
        if label == "dropout":
            # The word "never" spans roughly 10.41–10.63 seconds in this voice and take.
            stereo[round(10.38 * RATE) : round(10.70 * RATE), 0] = 0
        with wave.open(str(HERE / f"handoff-{label}.wav"), "wb") as wav:
            wav.setparams((2, 2, RATE, len(stereo), "NONE", "not compressed"))
            wav.writeframes(stereo.tobytes())


if __name__ == "__main__":
    generate()
