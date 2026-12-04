"""Reconcile observed outcomes and compute wall-clock workload summaries."""

from collections import Counter
from math import ceil
from statistics import median

from .traffic_inputs import TrafficCall


def distribution(values: list[float]) -> dict:
    values = sorted(values)
    result = {"sample": len(values), "median_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None}
    if values:
        result.update(median_ms=round(median(values), 3), p95_ms=round(values[ceil(len(values)*.95)-1], 3),
                      p99_ms=round(values[ceil(len(values)*.99)-1], 3), max_ms=round(values[-1], 3))
    return result


def alert_metrics(expected: list[dict], delivered: list[dict], extras: list[dict]) -> dict:
    values = [a["latency_ms"] for a in delivered]
    on_time = sum(ms <= 1000 for ms in values)
    return {**distribution(values), "expected": len(expected), "delivered": len(values),
            "missed": len(expected)-len(values), "extra": len(extras), "within_1000_ms": on_time,
            "pct_of_expected_within_1000_ms": round(on_time * 100/len(expected), 3) if expected else None,
            "pct_of_delivered_within_1000_ms": round(on_time * 100/len(values), 3) if values else None,
            "target_met": on_time * 100 >= 95 * len(expected) if expected else None}


def report_metrics(rows: list[dict]) -> dict:
    return {**distribution([r["latency_ms"] for r in rows if r["status"] == "ready"]),
            "calls": len(rows), "failed": sum(row["status"] == "failed" for row in rows),
            "unfinished": sum(row["status"] == "unfinished" for row in rows)}


def matched_reports(rows: list[dict]) -> dict:
    pairs = Counter(row["pair"] for row in rows if row["pair"] is not None)
    matching = [row for row in rows if pairs[row["pair"]] == 2]
    return {path: report_metrics([row for row in matching if row["path"] == path])
            for path in ("transcript", "recording")}


def reconcile_alerts(calls: list[TrafficCall], arrivals: dict, seen: dict) -> tuple[list[dict], list[dict]]:
    results, extras = [], []
    for case in calls:
        call_id = case.replay.call.call_id
        expected = set(case.expected)
        from_call = seen.get(call_id, {})
        for key in sorted(expected | set(from_call)):
            policy, outcome, turn, trigger = key
            receipt = arrivals.get((call_id, trigger))
            visible, alert_id = from_call.get(key, (None, None))
            expected_alert = key in expected
            matching = receipt is not None and visible is not None and visible >= receipt and expected_alert
            latency = round((visible-receipt)*1000, 3) if matching else None
            row = {"call_id": call_id, "scenario": case.replay.call.scenario, "policy": policy,
                   "outcome": outcome, "turn": turn, "trigger": trigger, "alert_id": alert_id,
                   "receipt_s": receipt, "visible_s": visible, "latency_ms": latency,
                   "start_interval": case.interval}
            if expected_alert:
                results.append(row)
            if visible is not None and not matching:
                extras.append(row)
    return results, extras


def interval_results(intervals, calls: list[dict], alerts: list[dict], extras: list[dict], samples: list[dict],
                     horizon: float) -> list[dict]:
    start = 0
    output = []
    for name, rate, length in (*intervals, ("drain", 0, max(0.0, horizon-sum(i[2] for i in intervals)))):
        end = start + length
        if not length:
            continue
        def during(at):
            return at is not None and start <= at < end

        expected = [a for a in alerts if during(a["receipt_s"])]
        matched = [a for a in expected if a["latency_ms"] is not None]
        extra = [a for a in extras if during(a["receipt_s"] if a["receipt_s"] is not None else a["visible_s"])]
        snapshots = [s for s in samples if during(s["at_s"])]
        offered = Counter(row["path"] for row in calls if during(row["offered_s"]))
        cohort = [a for a in alerts if a["start_interval"] == name]
        extra_cohort = [a for a in extras if a["start_interval"] == name]
        output.append({
            "interval": name, "start_s": start, "end_s": end, "offered_rate": float(rate),
            "offered": sum(offered.values()), "offered_recorded": offered["recording"],
            "completed": sum(during(row["end_committed_s"]) for row in calls),
            "turns": sum(during(at) for row in calls for at in row["turn_commits_s"]),
            "turns_per_s": round(sum(during(at) for row in calls for at in row["turn_commits_s"])/length, 3),
            "peak_active": max((s["active_calls"] for s in snapshots), default=0),
            "peak_live_backlog": max((s["live_backlog"] for s in snapshots), default=0),
            "peak_final_backlog": max((s["final_backlog"] for s in snapshots), default=0),
            "peak_recording_backlog": max((s["recording_backlog"] for s in snapshots), default=0),
            "by_receipt": alert_metrics(expected, matched, extra),
            "by_call_start": alert_metrics(cohort, [a for a in cohort if a["latency_ms"] is not None], extra_cohort),
        })
        start = end
    return output


def recovery(samples: list[dict], intervals) -> dict | None:
    names = {name: (rate, duration) for name, rate, duration in intervals}
    if "burst" not in names or "before" not in names:
        return None
    burst_at = names["before"][1]
    recovery_at = burst_at + names["burst"][1]
    keys = ("live_backlog", "final_backlog", "recording_backlog")
    before = [s for s in samples if s["at_s"] < burst_at]
    levels = {key: before[-1][key] for key in keys}
    after = [s for s in samples if s["at_s"] >= recovery_at]
    result = {"pre_burst_depth": levels, "seconds_to_recovery": None,
              "depth_at_cutoff": {key: samples[-1][key] for key in keys}}
    for first, second, third in zip(after, after[1:], after[2:]):
        if all(s[key] <= levels[key] for s in (first, second, third) for key in keys):
            result["seconds_to_recovery"] = round(first["at_s"]-recovery_at, 3)
            break
    return result
