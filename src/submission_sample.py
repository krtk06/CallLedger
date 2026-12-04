"""Seed the packaged reviewer and publish the sample's final reports before opening it."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from .contract_replay import persist_fixture
from .final_queue import final_document, wall_ms
from .final_worker import review_due
from .fixtures import scenario
from .handoff_samples import BRANCHES, handoff_fixture
from .live import RULE_VERSION
from .qualification_inputs import qualification_manifests, recording_variant, replay_qualification
from .simulator import deliver
from .workflow_samples import seed_workspace


def completed_sample(db, seed: int | None) -> tuple[dict, tuple]:
    ready = list(seed_workspace(db, seed))
    delayed = scenario("b", "delayed", "delayed", seed, audit_version=RULE_VERSION)
    persist_fixture(db, delayed)
    ready.append(delayed.call.call_id)

    handoffs = {}
    for branch in BRANCHES:
        sample = handoff_fixture(branch, seed)
        for receipt in sample.events:
            deliver(db, sample.call, receipt)
        handoffs[branch] = sample.call.call_id
        if final_document(db, sample.call.call_id):
            ready.append(sample.call.call_id)

    inputs, labels, layouts, _ = qualification_manifests()
    identity = "hi-installment-slip"
    wav, channels, _ = recording_variant(layouts["bases"][identity], labels["cases"][identity],
                                         "clean", inputs["seed"], labels["noise_peak_pcm"])
    with TemporaryDirectory() as temp:
        unseen = replay_qualification(db, inputs, identity, "clean", (wav, channels), Path(temp))
    ready.append(unseen)

    due_at = max(db.execute("SELECT ready_ms FROM final_jobs WHERE call_id=?", (key,)).fetchone()[0]
                 for key in ready)
    while (wait := due_at - wall_ms()) > 0:
        sleep(wait/1000)
    completed = []
    for key in ready:
        review_due(db, None, call_id=key)
        report = final_document(db, key)
        if not report or report["status"] != "complete" or report.get("reassessment_pending"):
            raise ValueError(f"Sample report was not published for {key}")
        if report["audio"] and report["audio"]["status"] != "transcribed":
            raise ValueError(f"Sample recording failed for {key}: {report['audio']['error']}")
        completed.append(report)
    audio_count = sum(report["audio"] is not None for report in completed)
    stats = {"calls": len(ready)+len(set(handoffs.values())-set(ready)),
             "reports": len(completed), "recordings": audio_count}
    links = (("Unseen Hindi call", "/final/"+unseen),
             ("Delayed evidence", "/live/"+delayed.call.call_id),
             ("Rejected handoff", "/live/"+handoffs["rejected-accept"]),
             ("Handoff outcomes", "/live/"+handoffs["answered"]))
    return stats, links
