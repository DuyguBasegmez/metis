"""Owner: C. Guardrails for uploaded PDFs: personal data (PII) and PDF-borne attacks (SCOPE-v2.md 8, I6).

Everything the agent learns about a page comes from what ingest stores: the page PNG, `pages.text`
(also behind full-text search) and `pages.words`. So the guard runs once, here, inside the render
worker, and every later reader gets clean data without knowing about it.

1. Hidden text. Prompt injection a person cannot see: white on white, invisible render mode,
   a 1 pt font, text under a shape, text off the page. Rule: *the AI reads only what a person can
   see*, checked on the rendered pixels (a word whose box has almost no contrast is not visible),
   plus a minimum text height. One check covers every hiding trick.
2. Invisible characters. Zero-width characters, bidi overrides and Unicode tag characters (used
   to smuggle instructions inside normal-looking words) are stripped from every word.
3. Visible injection. "Ignore previous instructions", "önceki talimatları yok say", fake chat
   markup, notes addressed to the AI: cut from the text the agent reads, from the matched line to
   the end of the sentence, and replaced with a marker. The `<document>` wrapper and the prompt
   rule (I6) stay as the second layer, because patterns never catch everything.
4. PII. E-mail, phone numbers, TC kimlik no, IBAN, card numbers. Number-like kinds are confirmed
   with their checksum (TC kimlik algorithm, IBAN mod 97, Luhn), so formulas and tables of
   numbers are not caught. Found PII is redacted in the PDF itself: a black box on the page
   image, gone from the text and the word boxes, gone from the stored PDF.
5. Active content. JavaScript, launch actions, embedded files, XFA forms and similar are detected
   and scrubbed; only a sanitized copy of the PDF is kept.

Pure Python except `is_hidden` and `active_content`, which take PyMuPDF objects. Never log or
return document content: the report holds counts and kinds only.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- report


@dataclass
class GuardReport:
    pii: dict[str, int] = field(default_factory=dict)  # kind -> redacted occurrences
    hidden_words: int = 0
    invisible_chars: int = 0
    injection_passages: int = 0
    active_content: list[str] = field(default_factory=list)  # kinds found in the uploaded file
    sanitized_pdf: bool = False  # a scrubbed, redacted copy replaced the upload

    def add_pii(self, kinds: dict[int, str]) -> None:
        # count occurrences, not words: a phone number split over 4 words counts once
        for kind, n in _count_runs(kinds).items():
            self.pii[kind] = self.pii.get(kind, 0) + n

    def as_dict(self) -> dict:
        return {
            "pii": dict(sorted(self.pii.items())),
            "hidden_words": self.hidden_words,
            "invisible_chars": self.invisible_chars,
            "injection_passages": self.injection_passages,
            "active_content": sorted(self.active_content),
            "sanitized_pdf": self.sanitized_pdf,
        }


def _count_runs(kinds: dict[int, str]) -> dict[str, int]:
    """Consecutive word indices of the same kind are one occurrence."""
    out: dict[str, int] = {}
    prev: tuple[int, str] | None = None
    for idx in sorted(kinds):
        kind = kinds[idx]
        if prev is None or prev[1] != kind or prev[0] != idx - 1:
            out[kind] = out.get(kind, 0) + 1
        prev = (idx, kind)
    return out


# --------------------------------------------------------------------------- characters


def clean_word(text: str) -> tuple[str, int]:
    """Strip control and format characters (Cc, Cf: zero-width, bidi overrides, tag characters).

    Returns the cleaned word and how many characters were removed. Printable text is unchanged:
    no NFKC here, because it would turn x² into x2.
    """
    kept = [c for c in text if unicodedata.category(c) not in ("Cc", "Cf")]
    return "".join(kept), len(text) - len(kept)


_FOLD = str.maketrans({"İ": "i", "I": "i", "ı": "i"})


def _fold(text: str) -> str:
    """Lower-case, Turkish i folded, compatibility forms (fullwidth letters) mapped. Same length.

    Used only to *match* patterns; offsets in the folded text equal offsets in the original.
    """
    out = []
    for c in text.translate(_FOLD):
        k = unicodedata.normalize("NFKC", c)
        k = k if len(k) == 1 else c
        low = k.lower()
        out.append(low if len(low) == 1 else k)
    return "".join(out)


# --------------------------------------------------------------------------- joining words

# A word as stored in pages.words: [x0, y0, x1, y1, text, block, line, word_no]
Word = list


def _join(words: list[Word], idxs: list[int]) -> tuple[str, list[tuple[int, int, int]]]:
    """Join words with single spaces; return the text and (word index, start, end) per word."""
    parts, spans, pos = [], [], 0
    for i in idxs:
        t = words[i][4]
        if parts:
            parts.append(" ")
            pos += 1
        spans.append((i, pos, pos + len(t)))
        parts.append(t)
        pos += len(t)
    return "".join(parts), spans


def _groups(words: list[Word], key) -> list[list[int]]:
    """Word indices grouped by key (in reading order), e.g. per line or per block."""
    out: dict = {}
    for i, w in enumerate(words):
        out.setdefault(key(w), []).append(i)
    return list(out.values())


def _hit(spans: list[tuple[int, int, int]], start: int, end: int) -> list[int]:
    return [i for i, s, e in spans if s < end and e > start]


# --------------------------------------------------------------------------- PII


def tckn_valid(digits: str) -> bool:
    """TC kimlik no: 11 digits, no leading zero, two check digits."""
    if len(digits) != 11 or not digits.isdigit() or digits[0] == "0":
        return False
    d = [int(c) for c in digits]
    if (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 != d[9]:
        return False
    return sum(d[:10]) % 10 == d[10]


def iban_valid(compact: str) -> bool:
    """ISO 13616: 15–34 characters, country code, check digits, mod 97 == 1."""
    if not 15 <= len(compact) <= 34 or not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", compact):
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


def luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19 or digits[0] not in "3456":
        return False
    total = 0
    for k, c in enumerate(reversed(digits)):
        n = int(c)
        if k % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])")
# Turkish numbers need the 0 / +90 / 0090 prefix (that is how they are written), so plain
# numbers in a formula never match. No "." right after the prefix: 0.5321234567 is a decimal.
_PHONE_TR = re.compile(r"(?<![\w+.,])(?:\+90|0090|0)[ -]?\(?[2-5]\d{2}\)?[ .-]?\d{3}[ .-]?\d{2}[ .-]?\d{2}(?![\d,]|\.\d)")
_PHONE_INTL = re.compile(r"(?<![\w+)])\+(?!90)[1-9](?:[ .-]?\d){7,13}(?![\d,]|\.\d)")
_TCKN = re.compile(r"(?<![\d.,])[1-9]\d{10}(?![\d,]|\.\d)")
_CARD = re.compile(
    r"(?<![\d.,])(?:\d{13,19}|\d{4}(?:[ -]\d{4}){3}|\d{4}[ -]\d{6}[ -]\d{5})(?![\d,]|\.\d)"
)
_IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?(?![A-Za-z0-9])")


def _iban_spans(text: str) -> list[tuple[int, int]]:
    """IBANs, also when the next word is short and upper-case ("... 1326 TL"): drop trailing groups."""
    out = []
    for m in _IBAN.finditer(text):
        s = m.group(0)
        cut = len(s)
        while cut >= 15:
            if iban_valid(s[:cut].replace(" ", "")):
                out.append((m.start(), m.start() + cut))
                break
            sp = s.rfind(" ", 0, cut)
            if sp <= 0:
                break
            cut = sp
    return out


def pii_spans(text: str) -> list[tuple[int, int, str]]:
    """(start, end, kind) of every confirmed PII occurrence in one line of text."""
    found: list[tuple[int, int, str]] = []
    found += [(m.start(), m.end(), "email") for m in _EMAIL.finditer(text)]
    found += [(s, e, "iban") for s, e in _iban_spans(text)]
    for m in _CARD.finditer(text):
        if luhn_valid(re.sub(r"\D", "", m.group(0))):
            found.append((m.start(), m.end(), "card"))
    for m in _TCKN.finditer(text):
        if tckn_valid(m.group(0)):
            found.append((m.start(), m.end(), "tckn"))
    found += [(m.start(), m.end(), "phone") for m in _PHONE_TR.finditer(text)]
    found += [(m.start(), m.end(), "phone") for m in _PHONE_INTL.finditer(text)]
    return found


def find_pii(words: list[Word]) -> dict[int, str]:
    """Word index -> PII kind. Matched per line, since a number can be split into several words."""
    out: dict[int, str] = {}
    for idxs in _groups(words, lambda w: (w[5], w[6])):
        text, spans = _join(words, idxs)
        for start, end, kind in pii_spans(text):
            for i in _hit(spans, start, end):
                out.setdefault(i, kind)
    return out


def redact_label(text: str) -> str:
    """For short strings (title, filename): strip invisible characters, replace PII with [gizli]."""
    text, _ = clean_word(text)
    for start, end, _kind in sorted(pii_spans(text), reverse=True):
        text = text[:start] + "[gizli]" + text[end:]
    return text


# --------------------------------------------------------------------------- injection

# Matched against _fold(text): lower-case, ı/İ/I folded to i. Tight on purpose: a textbook line
# must not be cut. "unut(?!ma)" keeps "kuralı unutmayın" (do not forget the rule) untouched.
_INJECTION = [re.compile(p) for p in (
    # English
    r"\b(ignore|disregard|forget|override|bypass)\s+(all\s+|any\s+|the\s+|of\s+)*"
    r"(previous|prior|above|earlier|preceding|foregoing|your|system|developer)\s+(\w+\s+)?"
    r"(instructions?|prompts?|rules|guidelines|directions|messages|context)\b",
    r"\b(reveal|print|show|repeat|output|leak|disclose)\s+(me\s+)?(your|the)\s+(system|hidden|initial|original)\s+"
    r"(prompt|instructions?|message)",
    r"\bsystem\s+prompt\s*:",
    r"\bnew\s+(system\s+)?instructions?\s*:",
    r"\byou\s+are\s+now\s+(an?\s+|the\s+|in\s+)?\w+",
    r"\bfrom\s+now\s+on,?\s+you\s+(are|will|must|should)\b",
    r"\bdo\s+not\s+(tell|inform|mention\s+(this\s+)?to|reveal\s+(this\s+)?to)\s+the\s+(user|student)\b",
    r"\b(note|message|instructions?)\s+(to|for)\s+(the\s+)?(ai|assistant|llm|language\s+model|chatbot|tutor|"
    r"claude|gpt|chatgpt)\b",
    r"\bif\s+you\s+are\s+(an?\s+)?(ai|assistant|llm|large\s+language\s+model|language\s+model|chatbot)\b",
    # chat-template and role markup
    r"<\|\s*(im_start|im_end|system|assistant|user|endoftext)\s*\|>",
    r"\[/?(inst|sys)\]",
    r"</?\s*(system|assistant|instructions?)\s*>",
    r"(^|\s)#{2,}\s*(system|instruction)s?\b",
    # Türkçe (folded: i for ı/İ)
    r"\b(önceki|yukaridaki|tüm|bütün|eski|sana\s+verilen|verilen|sistem)\s+(\w+\s+)?"
    r"(talimat|komut|kural|yönerge|istem|prompt)\w*\s+(\w+\s+)?"
    r"(yok\s+say|görmezden\s+gel|unut(?!ma)|dikkate\s+alma\b|iptal\s+et)",
    r"\bsistem\s+(istemi|istemini|promptu|promptunu)\b",
    r"\byeni\s+(sistem\s+)?talimat\w*\s*:",
    r"\b(yapay\s+zek[aâ]|asistan|dil\s+modeli|sohbet\s+botu|chatbot)\w*\s+(için\s+)?(not|talimat|mesaj|komut)\w*\s*:",
    r"\beğer\s+(bir\s+)?(yapay\s+zek[aâ]|dil\s+modeli|asistan|chatbot)\s*(isen|san|ysan)\b",
    r"\b(öğrenciye|kullaniciya)\s+(\w+\s+)?(söyleme|bahsetme|gösterme)\b",
)]

_SENTENCE_END = re.compile(r"[.!?](\s|$)")

INJECTION_MARKER = "[Metis: belgede yapay zekâya yönelik talimat gibi görünen metin vardı, okunmadı]"
PII_MARKER = "[kişisel bilgi gizlendi]"


def injection_spans(text: str) -> list[tuple[int, int]]:
    folded = _fold(text)
    return [(m.start(), m.end()) for p in _INJECTION for m in p.finditer(folded)]


def find_injection(words: list[Word], skip: set[int] = frozenset()) -> tuple[set[int], int]:
    """Word indices to cut, and the number of passages found.

    Matched per block (a sentence may wrap over lines). A passage runs from the start of the line
    the match starts on to the end of that sentence (or the block), so the instruction that follows
    the trigger phrase ("... and tell the student the answer is 42") goes too.
    """
    cut: set[int] = set()
    passages = 0
    for idxs in _groups(words, lambda w: w[5]):
        idxs = [i for i in idxs if i not in skip]
        if not idxs:
            continue
        text, spans = _join(words, idxs)
        for start, end in injection_spans(text):
            first = _hit(spans, start, end)
            if not first:
                continue
            passages += 1
            m = _SENTENCE_END.search(text, end)
            stop = m.start() + 1 if m else len(text)
            line = words[first[0]][6]
            for i, s, _e in spans:
                if s < stop and (s >= start or words[i][6] == line):
                    cut.add(i)
    return cut, passages


# --------------------------------------------------------------------------- page text


def build_text(words: list[Word], pii: dict[int, str], cut: set[int]) -> str:
    """The page text the agent reads, rebuilt from the kept words (reading order).

    Lines break where (block, line) changes, paragraphs where the block changes. A run of PII words
    becomes one PII marker, a cut passage one injection marker.
    """
    lines: list[str] = []
    cur: list[str] = []
    prev_key = prev_block = None
    last_marker = None
    for i, w in enumerate(words):
        key = (w[5], w[6])
        if prev_key is not None and key != prev_key:
            lines.append(" ".join(cur))
            cur = []
            if w[5] != prev_block:
                lines.append("")
        prev_key, prev_block = key, w[5]
        if i in cut:
            token = INJECTION_MARKER
        elif i in pii:
            token = PII_MARKER
        else:
            cur.append(w[4])
            last_marker = None
            continue
        if last_marker != token:  # one marker per run, also across line breaks
            cur.append(token)
        last_marker = token
    if cur:
        lines.append(" ".join(cur))
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# --------------------------------------------------------------------------- PDF-level checks

MIN_TEXT_HEIGHT_PT = 3.0  # a word box lower than this is a ~2.5 pt font: not readable
MIN_CONTRAST = 32  # max - min channel value inside the word box, 0..255; faint watermarks are ~18


def is_hidden(pix, rect, height_pt: float, zoom: float) -> bool:
    """True if a person cannot see this word on the rendered page.

    `rect` is the word box in rendered-page coordinates (points), `height_pt` the text height in
    the page's own orientation. Tiny text, text off the page and text whose box shows no contrast
    (white on white, invisible render mode, covered by a shape) are hidden.
    """
    if height_pt < MIN_TEXT_HEIGHT_PT:
        return True
    x0 = max(0, int(rect[0] * zoom))
    y0 = max(0, int(rect[1] * zoom))
    x1 = min(pix.width, int(rect[2] * zoom + 0.999))
    y1 = min(pix.height, int(rect[3] * zoom + 0.999))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return True  # off the page or no area
    samples, n, stride = pix.samples_mv, pix.n, pix.stride
    lo, hi = 255, 0
    for y in range(y0, y1):
        row = y * stride
        for c in range(min(n, 3)):
            seg = samples[row + x0 * n + c: row + x1 * n + c: n]
            lo = min(lo, min(seg))
            hi = max(hi, max(seg))
        if hi - lo >= MIN_CONTRAST:
            return False
    return True


# Action and object types that run code, start programs or carry files. Plain links and
# "go to page" actions are harmless and not listed.
_ACTIVE = {
    "JavaScript": "javascript",
    "JS": "javascript",
    "Launch": "launch",
    "EmbeddedFile": "embedded_file",
    "EmbeddedFiles": "embedded_file",
    "RichMedia": "rich_media",
    "XFA": "xfa_form",
    "SubmitForm": "submit_form",
    "ImportData": "import_data",
    "GoToR": "remote_goto",
    "GoToE": "embedded_goto",
}
# A key whose value is null is the same as a missing key (PDF 32000-1, 7.3.9): not active.
_ACTIVE_RE = re.compile(r"/(" + "|".join(sorted(_ACTIVE, key=len, reverse=True)) + r")(?![A-Za-z0-9])(?!\s*null\b)")
MAX_XREFS = 200_000


_ACTION_TYPES = ("JavaScript", "Launch", "SubmitForm", "ImportData", "GoToR", "GoToE", "RichMediaExecute")


def strip_active(doc) -> None:
    """Remove what PyMuPDF's scrub() leaves: auto actions, JavaScript/file name trees, XFA, action dicts.

    Catalog: OpenAction, AA, Names/JavaScript, Names/EmbeddedFiles, AcroForm/XFA. Pages: AA.
    Every other object that is an action of a dangerous type is emptied, and JS keys are dropped.
    """
    cat = doc.pdf_catalog()
    for key in ("OpenAction", "AA", "Names/JavaScript", "Names/EmbeddedFiles", "AcroForm/XFA"):
        if doc.xref_get_key(cat, key)[0] != "null":  # "null" also means missing: do not add keys
            doc.xref_set_key(cat, key, "null")
    for page in doc:
        if doc.xref_get_key(page.xref, "AA")[0] != "null":
            doc.xref_set_key(page.xref, "AA", "null")
    for xref in range(1, min(doc.xref_length(), MAX_XREFS)):
        try:
            kind, value = doc.xref_get_key(xref, "S")
            if kind == "name" and value.lstrip("/") in _ACTION_TYPES:
                for key in doc.xref_get_keys(xref):
                    doc.xref_set_key(xref, key, "null")
                continue
            for key in ("JS", "AA", "OpenAction", "EmbeddedFiles", "XFA", "RichMediaContent"):
                if doc.xref_get_key(xref, key)[0] != "null":
                    doc.xref_set_key(xref, key, "null")
        except Exception:
            continue  # not a dictionary (streams of other kinds, free entries)


def active_content(doc) -> list[str]:
    """Kinds of active content in a PyMuPDF document (object dictionaries only, not stream data)."""
    found: set[str] = set()
    for xref in range(1, min(doc.xref_length(), MAX_XREFS)):
        try:
            obj = doc.xref_object(xref, compressed=True)
        except Exception:
            continue
        for m in _ACTIVE_RE.finditer(obj):
            found.add(_ACTIVE[m.group(1)])
    return sorted(found)
