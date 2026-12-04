"""Browser displays for matched comparisons and monitoring windows."""

from collections import Counter
from datetime import date, timedelta
from html import escape
from urllib.parse import quote

from .final_assessment import POLICIES
from .release_review import COMPARE_LABELS, comparison, observed_trends, release_names
from .workflow_view import workspace_page

LANGUAGES = {"en": "English", "hi": "Hindi", "mixed": "Mixed English and Hindi", "unknown": "Unknown"}


def options(values, selected: str) -> str:
    return "".join(f'<option value="{escape(value)}"{" selected" if selected == value else ""}>'
                   f'{escape(label)}</option>' for value, label in values)


def report_links(calls: list[dict]) -> str:
    return "<br>".join(f'<a href="/final/{quote(call["call_id"], safe="")}">{escape(call["outcome"].title())}</a>'
                       for call in calls) or "No matching call"


def comparison_page(db, params: dict, style: str) -> bytes:
    names = release_names(db, paired=True)
    if not names:
        return workspace_page("Release comparison", "<p>No matched replay runs are available.</p>", style)
    baseline = params.get("baseline", names[0])
    candidate = params.get("candidate", names[-1] if len(names) > 1 else "")
    policy = params.get("policy", "accuracy")
    if baseline not in names or (candidate and candidate not in names) or policy not in POLICIES:
        raise ValueError("Choose a listed release and policy.")
    controls = (f'<form class="controls" method="get" action="/compare">'
                f'<label>Baseline release <select name="baseline">{options([(n,n) for n in names], baseline)}</select></label>'
                f'<label>Candidate release <select name="candidate">{options([(n,n) for n in names], candidate)}</select></label>'
                f'<label>Policy <select name="policy">{options([(p,p.title()) for p in POLICIES], policy)}</select></label>'
                '<button>Compare</button></form>')
    if baseline == candidate or not candidate:
        return workspace_page("Release comparison", controls + "<p>Select two different releases.</p>", style)
    pairs = comparison(db, baseline, candidate, policy)
    counts = Counter(pair["classification"] for pair in pairs)
    summary = " · ".join(f"{label} ({counts[key]})" for key, label in COMPARE_LABELS.items() if counts[key])
    rows = "".join(f'<tr><th scope="row">{escape(p["scenario"])}<br>'
                   f'<small>Replay {escape(p["replay"])} · {escape(p["rules"])}</small></th>'
                   f'<td>{report_links(p["baseline"])}</td><td>{report_links(p["candidate"])}</td>'
                   f'<td>{COMPARE_LABELS[p["classification"]]}</td></tr>' for p in pairs)
    table = (f'<div class="table-wrap"><table><thead><tr><th scope="col">Scenario</th>'
             f'<th scope="col">{escape(baseline)}</th><th scope="col">{escape(candidate)}</th>'
             f'<th scope="col">Result</th></tr></thead><tbody>{rows}</tbody></table></div>')
    return workspace_page("Release comparison", controls + f"<p>{summary}</p>" + table, style)


def observation_dates(start: str, end: str) -> tuple[str, str]:
    bounds = tuple(date.fromisoformat(value).isoformat() if value else "" for value in (start, end))
    if (start, end) != bounds or (start and end and start > end):
        raise ValueError("Choose a valid start and end date.")
    return bounds


def percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def language_mix(rows) -> dict:
    return {row["release"]: row["languages"] for row in rows if row["policy"] == POLICIES[0]}


def mix_summary(db, rows, start: str, end: str, release: str) -> str:
    previous = {}
    caption = ""
    if start and end:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        span = (last - first).days + 1
        if first.toordinal() > span:
            before_start = (first - timedelta(days=span)).isoformat()
            before_end = (first - timedelta(days=1)).isoformat()
            previous = language_mix(observed_trends(db, before_start, before_end, release))
            caption = f"<p>Previous window {before_start} through {before_end}. Changes are in percentage points.</p>"
    languages = []
    for name, current in language_mix(rows).items():
        prior = previous.get(name, {})
        current_total, prior_total = sum(current.values()), sum(prior.values())
        labels = []
        for lang in sorted(current.keys() | prior.keys()):
            count = current.get(lang, 0)
            ratio = count / current_total if current_total else None
            delta = ""
            if current_total and prior_total:
                change = 100 * (ratio - prior.get(lang, 0) / prior_total)
                delta = f", {change:+.1f} pp"
            labels.append(f"{LANGUAGES[lang]} {count} ({percent(ratio)}{delta})")
        languages.append(f"<p><strong>{escape(name)}</strong> · {' · '.join(labels) or 'No eligible calls'}</p>")
    return "<h2>Call mix by language</h2>" + caption + "".join(languages)


def trends_page(db, params: dict, style: str) -> bytes:
    names = release_names(db, paired=False)
    start, end = observation_dates(params.get("start", ""), params.get("end", ""))
    release = params.get("release", "")
    if release and release not in names:
        raise ValueError("Choose a listed release.")
    rows = observed_trends(db, start, end, release)
    select = options([("", "All releases"), *((name, name) for name in names)], release)
    controls = (f'<form class="controls" method="get" action="/trends">'
                f'<label>Release <select name="release">{select}</select></label>'
                f'<label>From (UTC) <input type="date" name="start" value="{start}"></label>'
                f'<label>Through (UTC) <input type="date" name="end" value="{end}"></label>'
                '<button>Apply filters</button></form>')
    definition = ("<p>Eligible calls are completed audit calls with a start date in the selected window. "
                  "Matched replays are excluded. A flagged call had a live flag, live violation, or final violation "
                  "for that policy. An assessed call has a current automated outcome of permitted or violation. "
                  "Both percentages use eligible calls as their denominator. A dash means no eligible calls.</p>")
    if not rows:
        return workspace_page("Observed trends", controls + definition + "<p>No observed calls are available.</p>", style)
    details = []
    for row in rows:
        name, policy = row["release"], row["policy"]
        items = "".join(f'<li><a href="/final/{quote(c["call_id"], safe="")}">{escape(c["scenario"])}</a>'
                        f' · {c["date"]} · {escape(c["outcome"].title())}{" · Flagged" if c["flagged"] else ""}</li>'
                        for c in row["calls"])
        calls = f'<details><summary>View {row["eligible"]} calls</summary><ul>{items}</ul></details>' if items else "—"
        details.append(f'<tr><th scope="row">{escape(name)}<br>{policy.title()}</th><td>{row["eligible"]}</td>'
                       f'<td>{row["flagged"]}</td><td>{row["assessed"]}</td><td>{percent(row["affected_rate"])}</td>'
                       f'<td>{percent(row["coverage"])}</td><td>{calls}</td></tr>')
    table = ('<div class="table-wrap"><table><thead><tr><th scope="col">Release and policy</th>'
             '<th scope="col">Eligible</th><th scope="col">Flagged</th><th scope="col">Assessed</th>'
             '<th scope="col">Affected-call rate</th><th scope="col">Assessment coverage</th><th scope="col">Calls</th>'
             '</tr></thead><tbody>' + "".join(details) + '</tbody></table></div>')
    return workspace_page("Observed trends", controls + definition + table + mix_summary(db, rows, start, end, release), style)
