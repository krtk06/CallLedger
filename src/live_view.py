"""Server-rendered projection of the live feed, including the exact source spans."""

from html import escape
from urllib.parse import quote
from .handoff_view import navigation, trace_section
from .evidence_view import evidence_text
from .workflow_view import NAV


def fragment(feed: dict) -> str:
    receipts = {e["event_id"]: e for e in feed["receipts"]}
    articles = []
    for alert in feed["alerts"]:
        event = receipts[alert["cause_event"]]
        text = event["payload"]["text"]
        parts = []
        offset = 0
        for start, end in alert["spans"]:
            parts.extend([escape(text[offset:start]), "<mark>", escape(text[start:end]), "</mark>"])
            offset = end
        parts.append(escape(text[offset:]))
        links = " · ".join(f'<a href="#{escape(quote(key, safe=""))}">{escape(key.rsplit("/", 1)[-1])}</a>'
                           for key in alert["evidence_ids"])
        action = ", ".join(c["kind"] for c in feed["commands"] if c["decision_id"] == alert["alert_id"])
        intent = f"<p>Requested actions · {escape(action)}</p>" if action else ""
        articles.append(f"""<article data-alert-id="{escape(alert['alert_id'])}" data-policy="{escape(alert['policy'])}"
 data-outcome="{escape(alert['outcome'])}" data-turn="{escape(event['payload']['turn_id'])}"
 data-trigger="{escape(alert['trigger_event'])}"><h3>{escape(alert['policy'].title())} · {escape(alert['outcome'])}</h3>
<p>{escape(alert['reason'])}</p><blockquote>{''.join(parts)}</blockquote>
<p>Agent · {escape(event['payload']['turn_id'])} · decision at {alert['decision_ms']/1000:.3f} s</p>
<p>Evidence · {links}</p>{intent}</article>""")
    entries = []
    handoff = feed.get("handoff")
    traced = {e["event_id"] for e in handoff["trace"]} if handoff else set()
    for event in receipts.values():
        if event["event_id"] in traced:
            continue
        label, detail = evidence_text(event)
        entries.append(f'<li id="{escape(event["event_id"])}"><span class="time">{event["received_ms"]/1000:.3f} s</span>'
                       f'<strong>{label}</strong><span>{detail}</span></li>')
    state = "Completed" if feed["completed"] else "Open"
    final = f'<p><a href="/final/{quote(feed["call_id"], safe="")}">Final review</a></p>' if feed["completed"] else ""
    return (f'<dl><div><dt>Call ID</dt><dd>{escape(feed["call_id"])}</dd></div><div><dt>Call status</dt>'
            f'<dd>{state}</dd></div></dl>{final}<h2>Live alerts</h2>'
            + ("".join(articles) or "<p>No alerts received.</p>")
            + trace_section(handoff)
            + "<h2>Received evidence</h2><ol>" + "".join(entries) + "</ol>")


def live_page(feed: dict, style: str, examples=()) -> bytes:
    route = "/api/live/" + quote(feed["call_id"], safe="")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Live call audit · CallLedger</title><link rel="icon" href="data:,"><style>{style}
article {{background:white;border-left:.25rem solid #33665d;padding:.7rem 1.25rem;margin:.8rem 0}}
article p,article h3 {{margin:.4rem 0}} blockquote {{margin:.6rem 0}} mark {{background:#fff0ba}}
li:target {{outline:2px solid #33665d;outline-offset:-2px}} a {{color:#17544d}}
</style></head><body><header><strong>CallLedger</strong>{NAV}</header>
<main><h1>Live call audit</h1><p role="status" id="connection"></p>
<div id="feed" data-url="{escape(route)}">{fragment(feed)}</div>{navigation(examples)}</main>
<script>
const feed = document.getElementById('feed');
let previous;
let etag;
async function refresh() {{
  try {{
    const headers = {{Accept:'text/html'}};
    if (etag) headers['If-None-Match'] = etag;
    const response = await fetch(feed.dataset.url, {{headers, cache:'no-store'}});
    if (response.status !== 304) {{
      if (!response.ok) throw Error(response.status);
      const content = await response.text();
      if (content !== previous) {{ feed.innerHTML = content; previous = content; }}
      etag = response.headers.get('ETag');
    }}
    document.getElementById('connection').textContent = '';
  }} catch {{
    document.getElementById('connection').textContent = 'Connection interrupted. Retrying…';
  }} finally {{ setTimeout(refresh, 350); }}
}}
refresh();
</script></body></html>""".encode("utf-8")
