"""Shared reviewer navigation and browser views for referred findings."""

from datetime import datetime, timezone
from hashlib import sha256
from hmac import new as hmac
from html import escape
import json
from secrets import token_bytes
from urllib.parse import quote, urlencode

from .case_review import ASSESSMENTS
from .handoff_view import trace_section

FORM_KEY = token_bytes(32)
NAV = """<nav aria-label="Review tools"><a href="/queue">Review queue</a>
<a href="/compare">Release comparison</a><a href="/trends">Observed trends</a></nav>"""

WORKFLOW_STYLE = """
main.workspace { width:min(94%,72rem); }
table { width:100%; border-collapse:collapse; margin:1rem 0 1.5rem; background:white; }
th,td { text-align:left; padding:.65rem .75rem; border-bottom:1px solid #dce4e2; vertical-align:top; }
th { background:#e5eeeb; }
.table-wrap { overflow-x:auto; }
.controls { display:flex; flex-wrap:wrap; align-items:end; gap:.75rem; margin:1rem 0; }
label { display:block; margin:.4rem 0; font-weight:600; }
select,textarea,input,button { font:inherit; }
select,input,textarea { padding:.4rem; border:1px solid #61746c; border-radius:.25rem; background:white; }
textarea { width:min(100%,45rem); }
button { color:#fff; background:#214c45; border:0; border-radius:.35rem; padding:.48rem .85rem; cursor:pointer; }
button:focus-visible, a:focus-visible { outline:2px solid #176c60; outline-offset:3px; }
audio { width:min(100%,34rem); }
mark { background:#fff0ba; color:#192b33; }
.disputed { background:#fff8da; border-left:.3rem solid #906c24; }
section { margin-bottom:1.4rem; }
.quiet { color:#4a5e64; }
"""
RECORDING_SEEK = """
<script>
const recording = document.getElementById("case-recording");
const seek = () => {
  const start = Number(recording.dataset.start);
  if (Number.isFinite(recording.duration) && start < recording.duration) {
    recording.currentTime = start;
  }
};
if (recording.readyState >= HTMLMediaElement.HAVE_METADATA) seek();
else recording.addEventListener("loadedmetadata", seek, { once: true });
</script>"""


def form_token(call_id: str, policy: str, revision: int, version: int) -> str:
    key = json.dumps([call_id, policy, revision, version], separators=(",", ":")).encode()
    return hmac(FORM_KEY, key, sha256).hexdigest()


def workspace_page(title: str, body: str, style: str) -> bytes:
    name = escape(title)
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<link rel="icon" href="data:,"><title>{name} · CallLedger</title><style>{style}{WORKFLOW_STYLE}</style>'
            f'<body><header><strong>CallLedger</strong>{NAV}</header><main class="workspace"><h1>{name}</h1>'
            f'{body}</main></body></html>').encode()


def queue_page(rows: list[dict], style: str, pending: int = 0, sample_links=()) -> bytes:
    content = "".join(
        f'<tr><td><a href="/case/{quote(row["call_id"], safe="")}?{urlencode({"policy":row["policy"]})}">'
        f'{escape(row["scenario"].replace("-", " ").capitalize())}</a></td>'
        f'<td>{escape(row["policy"].title())}</td><td>{escape(row["release"])}</td>'
        f'<td>{"Assessment saved" if row["assessed"] else "Awaiting assessment"}</td></tr>' for row in rows
    )
    table = ("<div class=table-wrap><table><thead><tr><th scope=col>Call</th><th scope=col>Policy</th>"
             "<th scope=col>Release</th><th scope=col>Status</th></tr></thead><tbody>"
             f"{content}</tbody></table></div>")
    note = (f'<p>{pending} {"call is" if pending == 1 else "calls are"} awaiting an automated report.</p>'
            if pending else "")
    empty = "" if pending else "<p>No calls have been referred for review.</p>"
    links = "".join(f'<li><a href="{escape(url)}">{escape(label)}</a></li>' for label, url in sample_links)
    samples = f'<nav aria-label="Sample cases"><ul>{links}</ul></nav>' if links else ""
    return workspace_page("Review queue", samples + note + (table if rows else empty), style)


def case_page(context: dict, style: str, message: str = "") -> bytes:
    first, latest, policy = context["original"], context["latest"], context["policy"]
    slug = quote(first["call_id"], safe="")
    revision, origin_revision = latest["revision"], first["revision"]
    original, current = first["policies"][policy], latest["policies"][policy]
    history = context["assessments"]
    version = history[0]["version"] if history else 0
    selected = history[0]["outcome"] if history else None
    note = history[0]["note"] if history else ""
    alternatives = " · ".join(f'<a href="/case/{slug}?policy={name}">{name.title()}</a>'
                              for name in context["available"] if name != policy)
    if alternatives:
        alternatives = f'<p>Other referred policies · {alternatives}</p>'
    reasons = "".join(f'<li>{escape(reason)}</li>' for reason in original["reasons"])
    revision_links = " · ".join(f'<a href="/final/{slug}?revision={n}">Revision {n}</a>' for n in latest["revisions"])
    revised = (f'<p>Latest automated finding · {escape(current["outcome"])} (revision {revision})</p>'
               if revision != origin_revision else "")
    new_reasons = "".join(f"<p>{escape(reason)}</p>" for reason in current["reasons"] if reason not in original["reasons"])
    status = f'<p role="status">{escape(message)}</p>' if message else ""
    why = (f'<section><h2>{policy.title()}</h2><p>Original automated finding · {escape(original["outcome"])} '
           f'(revision {origin_revision})</p><ul>{reasons}</ul>{revised}{new_reasons}'
           f'<p>Automated reports · {revision_links}</p>{alternatives}</section>')
    recording = ""
    if latest["audio"]:
        seek = context["audio_ms"] / 1000 if context["audio_ms"] is not None else 0
        recording = (f'<p>Disputed turn at {seek:.3f} s.</p><audio id="case-recording" aria-label="Call recording"'
                     f' data-start="{seek:.3f}" controls preload="metadata" src="/recordings/{slug}?mix=mono"></audio>'
                     + RECORDING_SEEK)
    turns = latest["turns"]
    at = next((i for i, turn in enumerate(turns) if turn["event_id"] == context["target"]), 0)
    excerpt = turns[max(0, at-2):at+3]
    entries = []
    for turn in excerpt:
        marked = turn["event_id"] == context["target"]
        attrs = ' id="disputed" class="disputed"' if marked else ""
        speaker = escape(turn["payload"]["speaker"].title())
        text = escape(turn["payload"]["text"])
        if marked:
            text = f'<mark>{text}</mark>'
        entries.append(f'<li{attrs}><span>{turn["occurred_ms"]/1000:.3f} s</span>'
                       f'<strong>{speaker}</strong><span class="speech">{text}</span></li>')
    transcript = ('<section><h2>Disputed evidence</h2>' + recording + "<ol>" + "".join(entries)
                  + f'</ol><p><a href="/final/{slug}">Full call evidence</a></p></section>')
    choices = "".join(f'<option value="{key}"{" selected" if key == selected else ""}>{label}</option>'
                      for key, label in ASSESSMENTS.items())
    assessments = []
    for assessment in history:
        saved = datetime.fromtimestamp(assessment["saved_ms"]/1000, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        assessments.append(f'<p><strong>{ASSESSMENTS[assessment["outcome"]]}</strong> · {saved} · '
                           f'<a href="/final/{slug}?revision={assessment["report_revision"]}">Evidence revision '
                           f'{assessment["report_revision"]}</a></p><p class="speech">{escape(assessment["note"])}</p>')
    form = (f'<section><h2>Human assessment</h2>{status}{"".join(assessments)}'
            f'<form method="post" action="/case/{slug}/assessment">'
            f'<input type="hidden" name="policy" value="{policy}"><input type="hidden" name="revision" value="{revision}">'
            f'<input type="hidden" name="version" value="{version}">'
            f'<input type="hidden" name="token" value="{form_token(first["call_id"], policy, revision, version)}">'
            '<label for="outcome">Decision</label><select id="outcome" name="outcome" required>'
            f'<option value="">Choose a decision</option>{choices}</select>'
            f'<label for="note">Notes (optional)</label><textarea id="note" name="note" rows="3" maxlength="2000">'
            f'{escape(note)}</textarea><p><button type="submit">Save assessment</button></p></form></section>')
    return workspace_page("Review case", transcript + why + form + trace_section(latest["handoff"], f"/final/{slug}"), style)
