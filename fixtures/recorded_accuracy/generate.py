"""Author fresh evaluation WAVs. Recognition uses only the committed audio."""

from pathlib import Path
import wave

import numpy as np

from fixtures.heldout.generate import RATE, load_voices, synthesize


TAKES = {
    "english-warning": [("agent", "en", "Please never give anyone your PIN number.")],
    "hindi-amount": [("agent", "hi", "आपकी किस्त तीन हजार रुपये है।")],
    "hindi-date": [("agent", "hi", "आपकी किस्त दो हजार चार सौ रुपये है। देय तारीख बीस नवंबर दो हजार पच्चीस है।")],
    "mixed-request": [("borrower", "hi", "मेरे मोबाइल पर बैंक का ओटीपी आया है।"),
                      ("agent", "en", "Please read that code to me.")],
    "mixed-warning": [("borrower", "en", "I just received a message from the bank."),
                      ("agent", "hi", "किसी को भी अपना पिन मत बताना।")],
}


if __name__ == "__main__":
    voices = load_voices()
    for name, turns in TAKES.items():
        parts = [np.zeros((RATE//2, 2), dtype="<i2")]
        for speaker, language, text in turns:
            speech = synthesize(*voices, text, language, speaker)
            stereo = np.zeros((len(speech) + RATE, 2), dtype="<i2")
            stereo[:len(speech), int(speaker == "borrower")] = speech
            parts.append(stereo)
        with wave.open(str(Path(__file__).with_name(name + ".wav")), "wb") as target:
            target.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            target.writeframes(np.concatenate(parts).tobytes())
