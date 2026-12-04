"""Seed paired release runs and a separate set of observed reminder calls."""

from dataclasses import replace
from uuid import NAMESPACE_URL, uuid5

from .fixtures import scenario
from .ingestion import accept
from .journaling import write_transaction
from .live import RULE_VERSION
from .review_demo import review_example

BASELINE = "reminder-1.0"
CANDIDATE = "reminder-1.1"


def sample_run(db, label: str, quote_case: str, release: str, seed: int, *, paired: bool,
               loan: str = "on-time", verification: str = "on-time", day: str = "2015-11-30",
               language: str = "en") -> str:
    template = scenario(quote_case, verification, loan, seed, audit_version=RULE_VERSION)
    kind = "paired" if paired else "observed"
    key = str(uuid5(NAMESPACE_URL, f"yubi/workspace-v1/{kind}/{label}/{release}/{seed}"))
    call = replace(template.call, call_id=key, scenario=label, agent_release=release,
                   started_utc=f"{day}T12:00:00Z", language=language)
    with write_transaction(db):
        for event in template.events:
            suffix = event.event_id.rsplit("/", 1)[-1]
            payload = event.payload
            if suffix == "quote" and language != "en":
                text = ("आपकी किस्त ९४५.६० डॉलर है, देय १ दिसंबर २०१५।" if language == "hi"
                        else "Aapki kist USD 945.60 hai, due 1 disambar 2015.")
                payload = replace(payload, text=text)
            accept(db, call, replace(event, call_id=key, event_id=f"{key}/{suffix}", payload=payload))
        if paired:
            db.execute("INSERT INTO paired_runs VALUES (?,?) ON CONFLICT DO NOTHING", (key, str(seed)))
    return key


def seed_workspace(db, seed: int | None) -> tuple[str, ...]:
    seed = 42 if seed is None else seed
    keys = []
    for label, before, after in (
        ("December reminder", "a", "b"),
        ("Overdue installment", "b", "b"),
        ("Installment amount", "c", "a"),
        ("Balance reminder", "d", None),
        ("Missing installment", "a", "a"),
        ("Scheduled payment", "a", "a"),
    ):
        for release, version in ((BASELINE, before), (CANDIDATE, after)):
            if version:
                keys.append(sample_run(db, label, version, release, seed, paired=True,
                                       loan="absent" if label == "Missing installment" else "on-time"))
    for sample in (
        ("Early reminder", "a", BASELINE, "2015-11-28", "en", "on-time"),
        ("Due-date reminder", "b", BASELINE, "2015-11-29", "en", "on-time"),
        ("Hindi reminder", "a", BASELINE, "2015-12-01", "hi", "on-time"),
        ("Mixed-language reminder", "a", CANDIDATE, "2015-11-30", "mixed", "on-time"),
        ("Pending verification", "a", CANDIDATE, "2015-12-01", "en", "absent"),
        ("Second Hindi reminder", "a", CANDIDATE, "2015-12-01", "hi", "on-time"),
    ):
        label, version, release, day, language, verification = sample
        keys.append(sample_run(db, label, version, release, seed, paired=False,
                               day=day, language=language, verification=verification))
    keys.append(review_example(db, "dropout", seed))
    return tuple(keys)
