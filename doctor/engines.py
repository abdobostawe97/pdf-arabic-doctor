"""Four real extractors. Each returns the same shape so the agent can compare."""
import subprocess


def _pypdf(path):
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)


def _pdfminer(path):
    from pdfminer.high_level import extract_text
    return extract_text(path)


def _pdftotext(path):
    try:
        out = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"],
                             capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise RuntimeError("pdftotext is not installed on this host")
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "pdftotext failed")
    return out.stdout


def _pdfium(path):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    try:
        return "\n".join(page.get_textpage().get_text_range() for page in doc)
    finally:
        doc.close()


EXTRACTORS = {"pypdf": _pypdf, "pdfminer": _pdfminer,
              "pdftotext": _pdftotext, "pdfium": _pdfium}


def extract(path: str, engine: str) -> dict:
    if engine not in EXTRACTORS:
        raise ValueError(f"unknown engine {engine!r}; known: {sorted(EXTRACTORS)}")
    text = EXTRACTORS[engine](path)
    return {"engine": engine, "text": text, "chars": len(text)}
