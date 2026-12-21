# Arabic PDF Doctor

An AI agent that debugs Arabic text extraction. Give it a PDF; it runs four real
extractors, works out which one is lying, repairs the text, and proves the repair
with a verification pass. Every model call and tool call is traced with
[Sentry Agent Tracing](https://docs.sentry.io/platforms/python/agent-tracing/).

Built on [pdf-arabic-fix](https://github.com/abdobostawe97/pdf-arabic-fix), the
library that makes Arabic render correctly in ReportLab and fpdf2 output.

## Why

Arabic PDFs extract badly, and *how* they extract badly depends on the tool:
pdfminer returns the line reversed, pypdf returns presentation forms, pdftotext
wraps the text in bidi control characters, PDFium returns clean base letters. So
"fix the text" is the wrong question. The right question is "which extractor is
wrong about this file, and how do I prove the fix?"

## The agent

| Tool | What it does |
| --- | --- |
| `list_engines` | the four extractors |
| `extract_text(pdf, engine)` | one extractor, one PDF |
| `diagnose_text(text)` | judge a single string |
| `compare_engines(pdf)` | extract with all four and group the results |
| `apply_fix(text, strategy)` | `nfkc`, `strip_controls`, `reverse_lines` |
| `rebuild_pdf(text, name)` | write a corrected PDF with pdf-arabic-fix |
| `verify_pdf(pdf, expected)` | re-extract with every engine and compare |
| `finish(report)` | stop and report |

Model: Gemini free tier, manual function calling, `gemini-flash-lite-latest` by
default with fallbacks.

## Run it

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...
export SENTRY_DSN=...            # optional; without it runs are not traced
python run.py --case pure_arabic --mode v2
streamlit run app.py
```

Cases: `pure_arabic`, `zwnj_persian`, `mixed_numbers`. The sample PDFs are built
at runtime with pdf-arabic-fix, so there are no binary fixtures in the repo.

## v1 vs v2

`--mode v1` keeps the three defects the write-up is about, so the traces can be
compared:

1. no extraction cache, so the same file is extracted again and again;
2. `diagnose_text` treats presentation forms as proof of visual order, which is
   true for pdfminer and false for pypdf, so it misdiagnoses;
3. `verify_pdf` compares raw strings, so bidi control characters make correct
   output look broken, and it raises instead of returning a verdict.

`--mode v2` fixes all three: a cache keyed on file and engine, a cross-engine
`compare_engines` tool, and a normalised comparison that folds presentation forms
and strips control characters before deciding.
