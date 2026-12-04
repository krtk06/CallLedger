"""Loopback browser endpoints for opening and assessing referrals."""

from hmac import compare_digest
from urllib.parse import parse_qs, quote, urlencode

from .case_review import ReviewConflict, case_context, save_assessment
from .storage import journal
from .workflow_view import case_page, form_token


def submit_assessment(path, call_id: str, environ, style: str):
    try:
        size = int(environ.get("CONTENT_LENGTH", "0"))
        content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip()
        if not 0 < size <= 32768 or content_type != "application/x-www-form-urlencoded":
            raise ValueError
        fields = parse_qs(environ["wsgi.input"].read(size).decode("utf-8"), keep_blank_values=True,
                          max_num_fields=6, strict_parsing=True, errors="strict")
        if set(fields) != {"policy", "revision", "version", "token", "outcome", "note"} or any(
                len(values) != 1 for values in fields.values()):
            raise ValueError
        form = {key: values[0] for key, values in fields.items()}
        policy = form["policy"]
        revision, version = int(form["revision"]), int(form["version"])
        if not 1 <= revision <= 2**63-1 or not 0 <= version < 2**63-1:
            raise ValueError
    except (ValueError, UnicodeError):
        return "400 Bad Request", b"Invalid assessment form", []
    expected = form_token(call_id, policy, revision, version)
    if not compare_digest(form["token"].encode("utf-8"), expected.encode("ascii")):
        return "403 Forbidden", b"Reopen the case before submitting an assessment.", []
    with journal(path) as db:
        try:
            save_assessment(db, call_id, policy, revision, version, form["outcome"], form["note"])
        except LookupError:
            return "404 Not Found", b"Case finding unavailable", []
        except ReviewConflict as error:
            context = case_context(db, call_id, policy)
            return "409 Conflict", case_page(context, style, str(error)), []
        except ValueError as error:
            context = case_context(db, call_id, policy)
            return "400 Bad Request", case_page(context, style, str(error)), []
    location = f"/case/{quote(call_id, safe='')}?{urlencode({'policy': policy, 'saved': '1'})}"
    return "303 See Other", b"", [("Location", location)]
