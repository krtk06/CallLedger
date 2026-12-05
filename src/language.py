"""Deterministic transcript normalization with offsets into the unmodified turn."""

from dataclasses import dataclass
from datetime import date
import re
import unicodedata
from itertools import groupby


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
RECORDED_ALIASES = {**ALIASES, "क़स्त": "installment", "कि़स्त": "installment", "अक्तूबर": "october",
                    "रुपय": "inr", "रूपए": "inr", "रूपये": "inr"}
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


def normalize(original: str, *, recorded: bool = False) -> Normalized:
    parts, offsets = [], []
    aliases = RECORDED_ALIASES if recorded else ALIASES
    for match in TOKENS.finditer(original):
        word = unicodedata.normalize("NFKC", match[0]).casefold().replace("’", "'")
        word = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in word)
        word = aliases.get(word, word)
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


# Hindi uses distinct words for the integers below one hundred.
HINDI_UNITS = {word: value for value, word in enumerate("""
शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस
पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस
सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ
इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर
पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्नासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी
अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे
""".split())}
HINDI_UNITS.update({"पांच": 5, "छः": 6, "पन्द्रह": 15})
HINDI_SCALES = {"सौ": 100, "हजार": 1000, "हज़ार": 1000, "लाख": 100000, "करोड़": 10000000}
# Keep fractional expressions together so a following integer cannot be mistaken for the full amount.
HINDI_FRACTIONS = {"साढ़े", "पौने", "सवा", "डेढ़", "ढाई", "दशमलव"}
HINDI_NUMBERS = HINDI_UNITS.keys() | HINDI_SCALES.keys() | HINDI_FRACTIONS


def hindi_number(words: list[str]) -> int | None:
    total, unit, previous_scale = 0, None, float("inf")
    for word in words:
        if word in HINDI_UNITS:
            if unit is not None:
                return None
            unit = HINDI_UNITS[word]
        elif word in HINDI_SCALES:
            scale = HINDI_SCALES[word]
            if not unit or scale >= previous_scale:
                return None
            total += unit * scale
            previous_scale, unit = scale, None
        else:
            return None
    return total + (unit or 0)


def spoken_hindi_values(norm: Normalized) -> Normalized:
    """Fold spoken integers for quote matching, retaining the original evidence offsets."""
    parts, offsets = [], []
    tokens = re.finditer(r"\S+", norm.text)
    for numeric, group in groupby(tokens, key=lambda m: m[0] in HINDI_NUMBERS):
        run = list(group)
        value = hindi_number([m[0] for m in run]) if numeric else None
        start, end = run[0].start(), run[-1].end()
        if parts:
            offsets.append(norm.offsets[start-1])
        if value is None:
            parts.append(norm.text[start:end])
            offsets.extend(norm.offsets[start:end])
        else:
            digits = str(value)
            parts.append(digits)
            offsets.extend([norm.span(start, end)] * len(digits))
    return Normalized(" ".join(parts), tuple(offsets))


DATE = re.compile(rf"\b(?:(?P<iso>\d{{4}}) - (?P<num>\d{{1,2}}) - (?P<day>\d{{1,2}})"
                  rf"|(?P<month>{MONTH}) (?P<md>\d{{1,2}})(?: (?:st|nd|rd|th))?(?: ,)? (?P<my>\d{{4}})"
                  rf"|(?P<dm>\d{{1,2}})(?: (?:st|nd|rd|th))? (?P<mon>{MONTH}) (?P<dy>\d{{4}}))\b")
NUMBER = r"\d+(?:,\d+)*(?:\.\d+)?"
MONEY = re.compile(rf"(?:(?P<pre>\busd\b|\binr\b|\$|₹)(?: \.)? (?P<a>{NUMBER})|"
                   rf"(?P<b>{NUMBER}) (?P<post>usd|inr)\b)")
TYPE = re.compile(r"\b(balance|remaining|outstanding|scheduled|installment|payment|repayment)\b")
BARE = re.compile(rf"\b(?P<kind>balance|installment|payment|repayment)(?: amount)?(?: is| equals| of| hai| है| :){{0,2}} (?P<amount>{NUMBER})\b")
NUMERIC_DATE = re.compile(r"\b(\d{1,2}) / (\d{1,2}) / (\d{4})\b")
SPOKEN_RUPEES = re.compile(r"\b(?P<kind>installment|balance) (?:[^ ,.!?।]+ ){1,5}?(?P<unit>inr) है(?: |$)")


def quotes(original: str, *, recorded: bool = False) -> tuple[Quote, ...]:
    norm = normalize(original, recorded=recorded)
    if recorded:
        norm = spoken_hindi_values(norm)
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
    if recorded:
        for m in SPOKEN_RUPEES.finditer(norm.text):
            unit_start, unit_end = norm.span(*m.span("unit"))
            if not any(q.span[0] <= unit_start and q.span[1] >= unit_end for q in found):
                field = "balance" if m["kind"] == "balance" else "scheduled"
                found.append(Quote(field, "unresolved amount", "INR", norm.span(*m.span())))
    return tuple(sorted(found, key=lambda q: q.span))
