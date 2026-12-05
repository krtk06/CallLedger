"""Score independent recording evidence with the production final-review rules."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from src.contracts import Call, LoanFact, Receipt, Verification
from src.final_assessment import reconcile, recorded_findings
from src.final_queue import attach_recording
from src.final_worker import recording_result
from src.fixtures import ROOT
from src.ingestion import accept
from src.journaling import timeline
from src.live import RULE_VERSION
from src.sample_setup import use_installed_runtime
from src.storage import journal


CASES = {
    # Language, effective verification time, expected disclosure/accuracy/credentials.
    "english-warning": ("en", 0, ("permitted", "permitted", "permitted")),
    "hindi-amount": ("hi", 0, ("permitted", "violation", "permitted")),
    "hindi-date": ("hi", 12000, ("violation", "violation", "permitted")),
    "mixed-request": ("mixed", 0, ("permitted", "permitted", "violation")),
    "mixed-warning": ("mixed", 0, ("permitted", "permitted", "permitted")),
}


def score():
    use_installed_runtime()
    results = []
    fact = LoanFact("loan", "1", "2025-10-01", "2025-11-01", "INR", "2025-10-15",
                    "2400.00", "0.00", "2400.00", "evaluation/schedule")
    with TemporaryDirectory() as folder, journal(Path(folder) / "fresh.db") as db:
        for key, (language, effective, expected) in CASES.items():
            call = Call(key, "recording", language, "evaluation", RULE_VERSION, "2025-10-14T12:00:00Z", "loan", "1")
            accept(db, call, Receipt(key+"/loan", key, 1, "loan", 0, 0, fact))
            verify = Verification(True, effective, "evaluation/ivr", True)
            accept(db, call, Receipt(key+"/verified", key, 2, "verification", effective, effective, verify))
            path = ROOT / "recorded_accuracy" / (key + ".wav")
            attach_recording(db, key, path, ("agent", "borrower"))
            audio = recording_result(db, key, None)
            if audio["status"] != "transcribed":
                raise RuntimeError(audio["error"])
            attributed, uncertain = recorded_findings(db, key, timeline(db, key), audio)
            policies = reconcile([], attributed, uncertain, audio, [])
            observed = {p: policies[p]["outcome"] for p in ("disclosure", "accuracy", "credentials")}
            results.append({"case": key, "sha256": sha256(path.read_bytes()).hexdigest(),
                            "expected": dict(zip(observed, expected, strict=True)), "observed": observed,
                            "segments": [{k: s[k] for k in ("speaker", "language", "text", "start_ms", "end_ms")}
                                         for s in audio["segments"]]})
    return results


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, ensure_ascii=True))
