"""The agent's tools. Every call is wrapped in a Sentry span.

MODE=v1 keeps the three bugs the write-up is about:
  * no extraction cache (the model can re-extract the same file forever)
  * diagnose_text judges one string in isolation, so an already-correct
    extraction gets "fixed" and ends up reversed
  * verify_pdf compares raw text, so bidi control characters make a correct
    PDF look broken, and it raises instead of returning a verdict
MODE=v2 fixes all three.
"""
import json
import os

import sentry_sdk

from . import textutil
from .engines import EXTRACTORS, extract
from .samples import CASES

MODE = "v2"
_CACHE = {}
_STATS = {"tool_calls": 0, "tool_errors": 0, "by_tool": {}, "repeated": 0}


class ToolError(RuntimeError):
    pass


def reset_stats():
    _STATS.update(tool_calls=0, tool_errors=0, by_tool={}, repeated=0)
    _CACHE.clear()


def stats():
    return dict(_STATS)


def _span(name, args):
    """One Sentry span per tool call, with the attributes Agent Tracing reads."""
    return sentry_sdk.start_span(
        name=f"execute_tool {name}",
        attributes={"sentry.op": "gen_ai.execute_tool",
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": name,
                    "gen_ai.tool.call.arguments": json.dumps(args, ensure_ascii=False)[:500]})


def _call(name, args, fn):
    _STATS["tool_calls"] += 1
    import time as _time
    _STATS["by_tool"][name] = _STATS["by_tool"].get(name, 0) + 1
    with _span(name, args) as span:
        try:
            result = fn(**args)
        except Exception as exc:
            _STATS["tool_errors"] += 1
            _log_demo(name, args, False, str(exc))
            span.status = "error"
            span.set_attribute("error.type", type(exc).__name__)
            span.set_attribute("sentry.status.message", str(exc)[:200])
            sentry_sdk.capture_exception(exc)
            raise
        _log_demo(name, args, True, None)
        span.set_attribute("gen_ai.tool.call.result", json.dumps(result, ensure_ascii=False)[:500])
        span.set_attribute("gen_ai.tool.call.result.size", len(json.dumps(result, ensure_ascii=False)))
        return result


def _log_demo(name, args, ok, error):
    path = os.environ.get("DEMO_LOG")
    if not path:
        return
    import time as _t
    with open(path, "a") as fh:
        fh.write(json.dumps({"t": round(_t.time(), 2), "tool": name,
                             "args": {k: (v[:60] if isinstance(v, str) else v) for k, v in args.items()},
                             "ok": ok, "error": (error or "")[:120]}, ensure_ascii=False) + "\n")


def list_engines():
    return {"engines": sorted(EXTRACTORS)}


def extract_text(pdf_path, engine):
    key = (pdf_path, engine)
    if MODE == "v2" and key in _CACHE:
        return dict(_CACHE[key], cached=True)
    result = extract(pdf_path, engine)
    text = result["text"]
    payload = {
        "engine": engine,
        "chars": result["chars"],
        "presentation_forms": textutil.has_presentation_forms(text),
        "bidi_controls": textutil.has_bidi_controls(text),
        "zwnj": textutil.has_zwnj(text),
        "preview": text[:120],
    }
    if MODE == "v2":
        _CACHE[key] = payload
    else:
        _STATS["repeated"] += 1 if key in _CACHE else 0
        _CACHE[key] = payload
    return dict(payload, cached=False)


def diagnose_text(text):
    """v1: judge the string alone. v2: needs the cross-engine picture, so it
    refuses to guess and points the agent at compare_engines."""
    if MODE == "v1":
        # The v1 defect: presentation forms are treated as proof of visual order.
        # True for pdfminer, false for pypdf, which keeps logical order.
        if textutil.has_presentation_forms(text):
            return {"verdict": "visual_order",
                    "evidence": "presentation forms present, so the line is reversed"}
        return {"verdict": "ok", "evidence": "base letters, nothing to do"}
    return {"verdict": "insufficient",
            "evidence": "call compare_engines; a single string cannot tell you which "
                        "extractor is lying"}


def compare_engines(pdf_path):
    """v2 only: extract with every engine and report who agrees with whom."""
    views = {}
    for engine in sorted(EXTRACTORS):
        try:
            views[engine] = textutil.normalize_for_compare(extract(pdf_path, engine)["text"])
        except Exception as exc:
            views[engine] = f"__error__: {exc}"
    tally = {}
    for engine, text in views.items():
        tally.setdefault(text, []).append(engine)
    majority = max(tally.values(), key=len)
    majority_text = views[majority[0]]
    outliers = [e for e, t in views.items() if t != majority_text]
    return {"groups": list(tally.values()), "majority": majority, "outliers": outliers}


def apply_fix(text, strategy):
    if strategy == "nfkc":
        return {"text": textutil.nfkc(text), "strategy": strategy}
    if strategy == "strip_controls":
        return {"text": textutil.strip_bidi_controls(text), "strategy": strategy}
    if strategy == "reverse_lines":
        return {"text": textutil.reverse_lines(text), "strategy": strategy}
    if strategy == "none":
        return {"text": text, "strategy": strategy}
    raise ToolError(f"unknown strategy {strategy!r}")


def rebuild_pdf(text, name):
    """Write a corrected PDF with the user's own library."""
    from reportlab.pdfgen import canvas
    from pdf_arabic_fix.reportlab_helper import draw_paragraph, register_font
    register_font()
    os.makedirs("out", exist_ok=True)
    if not name.lower().endswith(".pdf"):
        name = f"{name}.pdf"
    path = os.path.join("out", name)
    c = canvas.Canvas(path)
    draw_paragraph(c, text, 40, 780, 515, size=14)
    c.showPage()
    c.save()
    return {"path": path}


def verify_pdf(pdf_path, expected):
    if MODE == "v1":
        got = extract(pdf_path, "pdfminer")["text"]
        if got.strip() != expected.strip():
            raise ToolError("verification failed: extracted text does not match")
        return {"match": True}
    want = textutil.normalize_for_compare(expected)
    per_engine = {}
    for engine in sorted(EXTRACTORS):
        try:
            per_engine[engine] = textutil.normalize_for_compare(extract(pdf_path, engine)["text"]) == want
        except Exception as exc:
            per_engine[engine] = f"error: {exc}"
    return {"match": all(v is True for v in per_engine.values()), "per_engine": per_engine}


def finish(report):
    return {"report": report}


REGISTRY = {
    "list_engines": (list_engines, "List the available text extractors."),
    "extract_text": (extract_text, "Extract text from a PDF with one engine."),
    "diagnose_text": (diagnose_text, "Judge whether one extracted string is broken."),
    "compare_engines": (compare_engines, "Extract with every engine and group the results."),
    "apply_fix": (apply_fix, "Apply a repair strategy to a string."),
    "rebuild_pdf": (rebuild_pdf, "Write a corrected PDF from fixed text."),
    "verify_pdf": (verify_pdf, "Check that a PDF extracts to the expected text."),
    "finish": (finish, "Return the final report and stop."),
}
