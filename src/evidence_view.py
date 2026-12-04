"""Reviewer-facing labels for structured evidence receipts."""

from html import escape


def evidence_text(event: dict) -> tuple[str, str]:
    kind, body = event["kind"], event["payload"]
    if kind == "turn":
        return body["speaker"].title(), escape(body["text"])
    if kind == "verification":
        state = "Verification succeeded" if body["successful"] else "Verification failed"
        history = "Complete history" if body["complete_history"] else "Partial history"
        return "Verification", f'{state} at {body["effective_ms"]/1000:.3f} s. {history}.'
    if kind == "loan":
        currency = escape(body["currency"])
        return ("Installment", f'Due <time>{escape(body["due_date"])}</time>. '
                f'Scheduled {currency} {escape(body["scheduled"])} · Paid {currency} {escape(body["paid"])} · '
                f'Remaining {currency} {escape(body["balance"])}.')
    if kind == "observation":
        return "Simulator", escape(body["action"].replace("_", " ").capitalize())
    return "Call", "Call completed"
