"""Reviewer navigation and the simulator's observed handoff trace."""

from html import escape
from urllib.parse import quote

LABELS = {
    "pause_requested": "Pause requested", "agent_paused": "Voice agent paused",
    "transfer_started": "Transfer attempt started", "queue_entered": "Borrower entered the operator queue",
    "operator_connected": "Human operator connected", "operator_unavailable": "No operator available",
    "transfer_rejected": "Transfer service rejected the request",
    "callback_or_wait_offered": "Offered a callback or continued waiting",
    "callback_offered": "Offered a callback", "callback_accepted": "Borrower accepted the callback",
    "callback_declined": "Borrower declined the callback", "keep_waiting": "Borrower chose to keep waiting",
    "no_response": "No borrower response observed", "callback_requested": "Callback requested",
}


def navigation(examples) -> str:
    if not examples:
        return ""
    links = "".join(f'<li><a href="/live/{quote(call_id, safe="")}">{escape(label)}</a></li>'
                    for label, call_id in examples)
    return f'<nav aria-label="Handoff examples"><h2>Handoff examples</h2><ul>{links}</ul></nav>'


def trace_section(state: dict | None, evidence_url: str = "") -> str:
    if not state:
        return ""
    items = "".join(f'<li id="{escape(e["event_id"])}"><span class="time">{e["at_ms"]/1000:.3f} s</span>'
                    f'<span>{escape(LABELS[e["action"]])}</span></li>' for e in state["trace"])
    cause = escape(quote(state["cause_event"], safe=""))
    turn = escape(state["cause_event"].rsplit("/", 1)[-1])
    metrics = (("Voice agent", "Paused" if state["agent_paused"] else "Pause pending"),
               ("Borrower", "On call" if state["borrower_connected"] else "Call ended"),
               ("In operator queue", "Yes" if state["queued"] else "No"),
               ("Human connection observed", "Yes" if state["operator_connected"] else "No"),
               ("Transfer attempts", str(state["transfer_attempts"])),
               ("Callbacks requested", str(state["callbacks"])))
    summary = "".join(f"<div><dt>{key}</dt><dd>{value}</dd></div>" for key, value in metrics)
    return (f'<section><h2>Human handoff</h2><p>Triggered by <a href="{escape(evidence_url)}#{cause}">agent turn {turn}</a></p>'
            f'<dl>{summary}</dl><ol class="handoff-trace">{items}</ol></section>')
