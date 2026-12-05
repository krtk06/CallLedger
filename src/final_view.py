"""HTML rendering for final report revisions and their evidence."""

from html import escape
from urllib.parse import quote

from .handoff_view import trace_section
from .evidence_view import evidence_text
from .workflow_view import NAV


def render_final(report: dict, style: str) -> bytes:
    call_id = report["call_id"]
    slug = quote(call_id, safe="")
    title = "Final call review"
    if report["status"] == "pending":
        body = '<meta http-equiv="refresh" content="1"><p>Review pending. This page refreshes automatically.</p>'
    else:
        history = " · ".join(f'<a href="/final/{slug}?revision={n}">Revision {n}</a>' for n in report.get("revisions", []))
        notices = []
        if report.get("reassessment_pending"):
            notices.append('<meta http-equiv="refresh" content="1"><p>Reassessment pending.</p>')
        if report["case_id"]:
            notices.append(f'<p><a href="/case/{slug}">Review case</a></p>')
        if len(report.get("revisions", [])) > 1:
            notices.append(f'<p>Revision {report["revision"]}</p><nav aria-label="Report revisions">{history}</nav>')
        elif report["revision"] > 1:
            notices.append(f'<p>Revision {report["revision"]}</p>')
        audio = report["audio"]
        links = {turn["event_id"]: f'{turn["payload"]["speaker"].title()} at {turn["occurred_ms"]/1000:.3f} s'
                 for turn in report["turns"]}
        links.update({event["event_id"]: evidence_text(event)[0] for event in report["receipts"]})
        links.update({segment["id"]: f'Recording at {segment["start_ms"]/1000:.3f} s'
                      for segment in audio.get("segments", [])} if audio else {})
        causes = {alert["alert_id"]: alert["cause_event"] for alert in report["live_alerts"]}
        outcomes = []
        for policy, result in report["policies"].items():
            reasons = "".join(f"<p>{escape(reason)}</p>" for reason in result["reasons"])
            findings = []
            for label, key in (("Transcript", "transcript"), ("Recording", "recording"),
                               ("Unattributed audio", "unattributed_recording")):
                for finding in result[key]:
                    refs = " · ".join(f'<a href="#{quote(ref, safe="")}">{escape(links.get(ref, "Evidence"))}</a>'
                                      for ref in finding["evidence_ids"] if ref in links)
                    findings.append(f"<p>{label} · {escape(finding['reason'])} {refs}</p>")
            linked = " ".join(f'<a href="/live/{slug}#{quote(causes[a["alert_id"]], safe="")}">Live {escape(a["live_outcome"])}</a>'
                              for a in result["live_reconciliation"])
            new = f"<p>New violations in final review · {len(result['new_violations'])}</p>" if result["new_violations"] else ""
            outcomes.append(f"<section><h2>{escape(policy.title())} · {escape(result['outcome'])}</h2>"
                            f"{reasons}{''.join(findings)}{new}{linked}</section>")
        playback = ""
        if audio:
            message = ("<p>Transcription failed. The original recording is available to play.</p>"
                       if audio["status"] == "failed" else "")
            speech_lang = ' lang="hi"' if audio.get("settings", {}).get("language") == "hi" else ""
            entries = "".join(f'<li id="{escape(s["id"])}"><span>{s["start_ms"]/1000:.3f} s</span>'
                              f'<strong>{escape(s["speaker"].title())}</strong><span{speech_lang}>{escape(s["text"])}</span></li>'
                              for s in audio.get("segments", []))
            playback = ('<section><h2>Call recording</h2>'
                        f'<audio aria-label="Call recording" controls preload="metadata" src="/recordings/{slug}?mix=mono"></audio>'
                        f'{message}{f"<h3>Recording transcript</h3><ol>{entries}</ol>" if entries else ""}</section>')
        transcript = "".join(f'<li id="{escape(t["event_id"])}"><span>{t["occurred_ms"]/1000:.3f} s</span>'
                             f'<strong>{escape(t["payload"]["speaker"].title())}</strong>'
                             f'<span>{escape(t["payload"]["text"])}</span></li>' for t in report["turns"])
        receipts = []
        for event in report["receipts"]:
            if event["kind"] not in {"loan", "verification"}:
                continue
            label, detail = evidence_text(event)
            receipts.append(f'<li id="{escape(event["event_id"])}"><span>{event["received_ms"]/1000:.3f} s</span>'
                            f'<strong>{label}</strong><span>{detail}</span></li>')
        records = "<h2>Received records</h2><ol>" + "".join(receipts) + "</ol>" if receipts else ""
        body = (playback + "".join(notices + outcomes) + trace_section(report["handoff"])
                + f"<h2>Live transcript</h2><ol>{transcript}</ol>" + records)
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<link rel="icon" href="data:,"><title>{title} · CallLedger</title><style>{style}</style>'
            f'<body><header><strong>CallLedger</strong>{NAV}</header><main><h1>{title}</h1>'
            f'{body}</main></body></html>').encode()
