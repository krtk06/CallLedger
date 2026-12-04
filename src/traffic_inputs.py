"""Fixed, independently labeled call inputs and rational open-loop schedules."""

from dataclasses import dataclass
from fractions import Fraction

from .fixtures import ROOT, Replay
from .handoff_samples import handoff_fixture, simulation_fixture
from .qualification_inputs import qualification_manifests, qualification_replay


BASELINE = Fraction(100_000, 86_400)
WINDOW = Fraction(100_000, 36_000)
PROFILES = {
    "baseline": (("baseline", BASELINE, 75),),
    "window": (("window", WINDOW, 75),),
    "burst": (("before", WINDOW, 35), ("burst", WINDOW * 3, 15), ("recovery", WINDOW, 40)),
    "repeat": (("repeat", WINDOW, 75),),
    "stress": (("stress", WINDOW * 10, 15),),
}
DEFAULT_SEED = 7021
Expected = tuple[str, str, str, str]


@dataclass(frozen=True)
class TrafficCall:
    replay: Replay
    start: float
    interval: str
    expected: tuple[Expected, ...]
    recording: str | None
    pair: int | None


def arrival_times(intervals):
    offset = 0
    for name, rate, duration in intervals:
        position = 0
        while position < rate * duration:
            yield name, float(offset + position / rate)
            position += 1
        offset += duration


def traffic_inputs(intervals, seed: int) -> tuple[list[TrafficCall], dict]:
    source, labels, layouts, hashes = qualification_manifests()
    templates = tuple(source["bases"])
    calls = []
    for n, (interval, start) in enumerate(arrival_times(intervals)):
        block, slot = divmod(n, 16)
        pair = block if slot < 2 else None
        if pair is None and slot in (7, 14):
            replay = simulation_fixture(handoff_fixture("answered", seed), f"traffic-{n}")
            expected = (("credentials", "flagged", "t1", "t1"), ("credentials", "violation", "t2", "t2"))
            calls.append(TrafficCall(replay, start, interval, expected, None, None))
            continue
        case = templates[(block if pair is not None else n) % len(templates)]
        replay = qualification_replay(source, case, f"traffic-{seed}-{n}")
        label = labels["cases"][case]
        expected = []
        for policy, verdict in label["reference"].items():
            if verdict == "violation":
                turn = label["policy_turns"][policy]
                expected.append((policy, verdict, turn, label["first_live_sufficient"][policy]))
                if policy == "disclosure":
                    expected.append((policy, "flagged", turn, turn))
        audio = layouts["bases"][case]["clean_file"]
        calls.append(TrafficCall(replay, start, interval, tuple(expected),
                                 str(ROOT / "heldout" / audio) if slot == 0 else None, pair))
    return calls, hashes
