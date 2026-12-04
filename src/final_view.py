"""HTML rendering for final report revisions and their evidence."""

from html import escape
from urllib.parse import quote

from .handoff_view import trace_section


def render_final(report: dict, style: str) -> bytes:
    call_id = report["call_id"]
    slug = quote(call_id, safe="")
    title = "Final call review"
    if report["status"] == "pending":
        body = '<meta http-equiv="refresh" content="1"><p>Review pending. This page refreshes automatically.</p>'
    else:
        history = " · ".join(f'<a href="/final/{slug}?revision={n}">Revision {n}</a>' for n in report.get("revisions", []))
        notices = [f'<p>Revision {report["revision"]}</p>']
        if report.get("reassessment_pending"):
            notices.append('<meta http-equiv="refresh" content="1"><p>Reassessment pending.</p>')
        if report["case_id"]:
            notices.append(f'<p>Review case <a href="/case/{slug}">{escape(call_id)}</a></p>')
        if history:
            notices.append(f'<nav aria-label="Report revisions">{history}</nav>')
        outcomes = []
        for policy, result in report["policies"].items():
            reasons = "".join(f"<p>{escape(reason)}</p>" for reason in result["reasons"])
            findings = []
            for label, key in (("Transcript", "transcript"), ("Recording", "recording"),
                               ("Unattributed audio", "unattributed_recording")):
                for finding in result[key]:
                    refs = " · ".join(f'<a href="#{quote(ref, safe="")}">{escape(ref.rsplit("/", 1)[-1])}</a>'
                                      for ref in finding["evidence_ids"])
                    findings.append(f"<p>{label} · {escape(finding['reason'])} {refs}</p>")
            causes = {a["alert_id"]: a["cause_event"] for a in report["live_alerts"]}
            linked = " ".join(f'<a href="/live/{slug}#{quote(causes[a["alert_id"]], safe="")}">Live {escape(a["live_outcome"])}</a>'
                              for a in result["live_reconciliation"])
            new = f"<p>New violations in final review · {len(result['new_violations'])}</p>" if result["new_violations"] else ""
            outcomes.append(f"<section><h2>{escape(policy.title())} · {escape(result['outcome'])}</h2>"
                            f"{reasons}{''.join(findings)}{new}{linked}</section>")
        audio = report["audio"]
        playback = ""
        if audio:
            details = (" · ".join(escape(str(v)) for v in audio.get("settings", {}).values())
                       if audio["status"] == "transcribed" else escape(audio["error"]))
            entries = "".join(f'<li id="{escape(s["id"])}"><span>{s["start_ms"]/1000:.3f} s</span>'
                              f'<strong>{escape(s["speaker"].title())}</strong><span>{escape(s["text"])}</span></li>'
                              for s in audio.get("segments", []))
            playback = (f'<section><h2>Recording · {escape(audio["status"])}</h2><p>{escape(audio["source"])}</p>'
                        f'<audio controls preload="metadata" src="/recordings/{slug}"></audio>'
                        f'<p>{details}</p><ol>{entries}</ol></section>')
        transcript = "".join(f'<li id="{escape(t["event_id"])}"><span>{t["occurred_ms"]/1000:.3f} s</span>'
                             f'<strong>{escape(t["payload"]["speaker"].title())}</strong>'
                             f'<span>{escape(t["payload"]["text"])}</span></li>' for t in report["turns"])
        receipts = "".join(f'<li id="{escape(e["event_id"])}"><span>{e["received_ms"]/1000:.3f} s</span>'
                           f'<strong>{escape(e["kind"].title())}</strong>'
                           f'<span>{escape(str(e["payload"] or "Call completed"))}</span></li>'
                           for e in report["receipts"] if e["kind"] != "observation")
        body = ("".join(notices + outcomes) + trace_section(report["handoff"]) + playback
                + f"<h2>Transcript</h2><ol>{transcript}</ol><h2>Received records</h2><ol>{receipts}</ol>")
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<link rel="icon" href="data:,"><title>{title}</title><style>{style}</style>'
            f'<body><header><strong>Yubi</strong> Call review</header><main><h1>{title}</h1>'
            f'<p>{escape(call_id)}</p>{body}</main></body></html>').encode()
