"""Deterministic transcript normalization with offsets into the unmodified turn."""

from dataclasses import dataclass
from datetime import date
import re
import unicodedata


# Each alias maps one original token. Expansions retain that token's source span.
GROUPS = {
    "otp": "ओटीपी ओटिपी", "pin": "पिन", "code": "कोड",
    "tell": "बताइए बताइये बताएं बताओ बताएँ बताना bataiye bataye bataie batayen bataiyee bataiyega batao batana bataiyein",
    "share": "शेयर साझा", "give": "दीजिए दीजिये दें dijiye",
    "not": "मत नहीं नही mat nahi nahin", "me": "मुझे mujhe muje",
    "which": "कौनसा kaunsa konsa", "received": "मिला आया aaya aya mila",
    "reference": "संदर्भ रेफरेंस", "receipt": "रसीद rasid raseed",
    "installment": "किस्त क़िस्त किश्त किस्तें kist kisht qist instalment emi ईएमआई",
    "balance": "बकाया शेष baki baaki bakaya bakaaya shesh बैलेंस",
    "loan": "ऋण लोन कर्ज karz rin", "due": "देय dey",
    "usd": "डॉलर डालर dollar dollars", "inr": "रुपये रुपए रुपये रुपया rupees rupee rupaye rupay rs",
    "january": "जनवरी jan janvari", "february": "फरवरी feb farvari",
    "march": "मार्च mar", "april": "अप्रैल apr", "may": "मई mai",
    "june": "जून jun", "july": "जुलाई jul", "august": "अगस्त aug",
    "september": "सितंबर सितम्बर sep sept", "october": "अक्टूबर oct",
    "november": "नवंबर नवम्बर nov", "december": "दिसंबर दिसम्बर dec disambar disamber december",
}
ALIASES = {alias: word for word, aliases in GROUPS.items() for alias in aliases.split()}
MONTHS = "january february march april may june july august september october november december".split()
MONTH = "(?:" + "|".join(MONTHS) + ")"
TOKENS = re.compile(r"\d+(?:[,.]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?|[^\s]", re.UNICODE)
# Python's word class excludes Devanagari vowel signs. Match whole script words first.
TOKENS = re.compile(r"[ऀ-ॣॱ-ॿ]+|" + TOKENS.pattern)


@dataclass(frozen=True)
class Normalized:
    text: str
    offsets: tuple[tuple[int, int], ...]

    def span(self, start: int, end: int) -> tuple[int, int]:
        return self.offsets[start][0], self.offsets[end - 1][1]


def normalize(original: str) -> Normalized:
    parts, offsets = [], []
    for match in TOKENS.finditer(original):
        word = unicodedata.normalize("NFKC", match[0]).casefold().replace("’", "'")
        word = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in word)
        word = ALIASES.get(word, word)
        if parts:
            offsets.append((match.start(), match.start()))
        parts.append(word)
        offsets.extend([match.span()] * len(word))
    return Normalized(" ".join(parts), tuple(offsets))


@dataclass(frozen=True)
class Quote:
    field: str
    value: str
    currency: str | None
    span: tuple[int, int]


DATE = re.compile(rf"\b(?:(?P<iso>\d{{4}}) - (?P<num>\d{{1,2}}) - (?P<day>\d{{1,2}})"
                  rf"|(?P<month>{MONTH}) (?P<md>\d{{1,2}})(?: (?:st|nd|rd|th))?(?: ,)? (?P<my>\d{{4}})"
                  rf"|(?P<dm>\d{{1,2}})(?: (?:st|nd|rd|th))? (?P<mon>{MONTH}) (?P<dy>\d{{4}}))\b")
NUMBER = r"\d+(?:,\d+)*(?:\.\d+)?"
MONEY = re.compile(rf"(?:(?P<pre>\busd\b|\binr\b|\$|₹)(?: \.)? (?P<a>{NUMBER})|"
                   rf"(?P<b>{NUMBER}) (?P<post>usd|inr)\b)")
TYPE = re.compile(r"\b(balance|remaining|outstanding|scheduled|installment|payment|repayment)\b")
BARE = re.compile(rf"\b(?P<kind>balance|installment|payment|repayment)(?: amount)?(?: is| equals| of| hai| है| :){{0,2}} (?P<amount>{NUMBER})\b")
NUMERIC_DATE = re.compile(r"\b(\d{1,2}) / (\d{1,2}) / (\d{4})\b")


def quotes(original: str) -> tuple[Quote, ...]:
    norm = normalize(original)
    found = []
    for m in NUMERIC_DATE.finditer(norm.text):
        a, b, year = map(int, m.groups())
        if 1 <= a <= 12 and 1 <= b <= 12 and a != b:
            value = "ambiguous date " + original[slice(*norm.span(*m.span()))]
        else:
            month, day = (b, a) if a > 12 else (a, b)
            try:
                value = date(year, month, day).isoformat()
            except ValueError:
                value = "invalid date " + m[0]
        found.append(Quote("date", value, None, norm.span(*m.span())))
    for m in DATE.finditer(norm.text):
        if m["iso"]:
            year, month, day = int(m["iso"]), int(m["num"]), int(m["day"])
        else:
            year = int(m["my"] or m["dy"])
            month = MONTHS.index(m["month"] or m["mon"]) + 1
            day = int(m["md"] or m["dm"])
        try:
            value = date(year, month, day).isoformat()
        except ValueError:
            value = f"invalid date {year:04}-{month:02}-{day:02}"
        found.append(Quote("date", value, None, norm.span(*m.span())))
    last = 0
    for m in MONEY.finditer(norm.text):
        prefix = norm.text[last:m.start()]
        suffix = norm.text[m.end():].split(",", 1)[0]
        kinds = TYPE.findall(prefix) or TYPE.findall(suffix)
        field = "balance" if any(k in {"balance", "remaining", "outstanding"} for k in kinds) else "scheduled"
        unit = m["pre"] or m["post"]
        currency = {"$": "USD", "₹": "INR"}.get(unit, unit.upper())
        found.append(Quote(field, (m["a"] or m["b"]).replace(",", ""), currency, norm.span(*m.span())))
        last = m.end()
    for m in BARE.finditer(norm.text):
        span = norm.span(*m.span("amount"))
        if any(a < span[1] and span[0] < b for a, b in (q.span for q in found)):
            continue
        field = "balance" if m["kind"] == "balance" else "scheduled"
        found.append(Quote(field, m["amount"].replace(",", ""), None, span))
    return tuple(sorted(found, key=lambda q: q.span))
