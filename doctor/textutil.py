"""Text checks used by the agent's tools. Deliberately small and explainable."""
import unicodedata

BIDI_CONTROLS = set("\u202a\u202b\u202c\u202d\u202e\u200e\u200f\u2066\u2067\u2068\u2069")
PRESENTATION_RANGES = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def has_presentation_forms(text: str) -> bool:
    return any(any(lo <= ord(ch) <= hi for lo, hi in PRESENTATION_RANGES) for ch in text)


def has_bidi_controls(text: str) -> bool:
    return any(ch in BIDI_CONTROLS for ch in text)


def strip_bidi_controls(text: str) -> str:
    return "".join(ch for ch in text if ch not in BIDI_CONTROLS)


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def has_zwnj(text: str) -> bool:
    return "\u200c" in text


def reverse_lines(text: str) -> str:
    """Visual -> logical for line-reversed extractors (pdfminer family)."""
    return "\n".join(line[::-1] for line in text.split("\n"))


def looks_visual_order(text: str) -> bool:
    """Cheap heuristic: in visual order the Arabic text tends to start with a
    letter that is a final/initial form at the wrong end. We approximate by
    checking whether the first strong character is a presentation form whose
    joining type suggests it belongs at the end of a word."""
    stripped = strip_bidi_controls(text).strip()
    if not stripped:
        return False
    first = stripped[0]
    last = stripped[-1]
    # Final forms (FE70-FEFF tail block) at the start of a line is the giveaway.
    return 0xFE70 <= ord(first) <= 0xFEFF and not (0xFE70 <= ord(last) <= 0xFEFF)


def normalize_for_compare(text: str) -> str:
    """What a fair comparison between two extractors needs: controls stripped,
    presentation forms folded to base letters, whitespace collapsed."""
    t = nfkc(strip_bidi_controls(text))
    return " ".join(t.split())
