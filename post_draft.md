# Arabic PDF Doctor: what Sentry traces showed when my agent trusted the wrong extractor

This is a submission for the Sentry Agent Tracing Challenge.

## What I Built

Arabic PDF Doctor is an AI agent that debugs Arabic text extraction. You give it a PDF; it runs four real extractors over the same file, works out which one is lying about the text, repairs the text, and then proves the repair with a verification pass. It is built on [pdf-arabic-fix](https://github.com/abdobostawe97/pdf-arabic-fix), my library that makes Arabic render correctly in ReportLab and fpdf2 output.

The problem it exists for is simple and annoying: the same Arabic PDF extracts four different ways depending on the tool.

| Extractor | What it returns for `تقرير أداء المتجر — ديسمبر ٢٠٢٦` |
| --- | --- |
| pdfminer.six | the line reversed |
| pypdf | presentation forms (U+FE70–U+FEFF), number first |
| pdftotext | logical text, wrapped in bidi controls (U+202B / U+202C) |
| PDFium | base letters, logical order, correct |

So "fix the text" is the wrong question. The right question is "which extractor is wrong about this file, and how do I prove the fix?"

The agent has eight tools: `list_engines`, `extract_text`, `diagnose_text`, `compare_engines`, `apply_fix`, `rebuild_pdf`, `verify_pdf`, `finish`. The model is a Gemini free-tier model (`gemini-flash-lite-latest`) driven by manual function calling, so every tool call is mine to instrument rather than something hidden inside a framework.

## Demo

Live app: **[pdf-arabic-doctor.streamlit.app](https://pdf-arabic-doctor-infn2cfwdpgdjvzx5nu6gp.streamlit.app/)** — pick a sample PDF, press "Run the doctor", and watch the report come back. No login, no key needed.

Video (40s, built from a real run): attached at the top of this post, and in the repo at [`docs/arabic-pdf-doctor-demo.mp4`](https://github.com/abdobostawe97/pdf-arabic-doctor/blob/main/docs/arabic-pdf-doctor-demo.mp4).

## Code

[github.com/abdobostawe97/pdf-arabic-doctor](https://github.com/abdobostawe97/pdf-arabic-doctor)

## How I Traced My Agent with Sentry

`sentry-sdk==3.1.0`, with `traces_sample_rate=1.0` and `data_collection={"gen_ai": {"inputs": True, "outputs": True}}`. The Google Gen AI integration instruments the model call itself, so each turn produces a `gen_ai.chat` span plus the raw `http.client` POST to `generativelanguage.googleapis.com` nested inside it. Token counts come from the provider's usage metadata, which is why the cost column in Sentry matches my own numbers.

Each tool call is wrapped in my own span:

```python
sentry_sdk.start_span(
    name=f"tool.{name}",
    attributes={"gen_ai.tool.name": name,
                "gen_ai.tool.call.arguments": json.dumps(args)[:500]})
```

The whole run sits inside one `gen_ai.invoke_agent` span named `arabic-pdf-doctor run`, tagged with `agent.version` (`v1` or `v2`) and `agent.case`, and shipped with a `release` of `pdf-arabic-doctor@v1` or `@v2`. That tag and release split is what made the before/after comparison possible: same project, same dashboards, two populations of traces I could compare directly.

## What the Traces Showed

### How the agent performs

One complete run is 7 to 10 model turns, 6.7k to 12.5k tokens, and 10 to 34 seconds. Inside a single trace the split is clear: the `gen_ai.chat` spans own almost all of the wall time (0.5s to 6s each), the tool spans are sub-millisecond, and the one tool that does real work is `pdftotext`, whose `subprocess` span shows up at 27–41ms. The cost column in the LLM Calls view reads under one cent per run on the free tier.

### What went wrong

The v1 build had three defects, and the traces named all three.

**1. The verifier raised instead of answering.** `verify_pdf` in v1 compared raw strings. pdftotext returns logical text wrapped in bidi control characters, so a perfectly good PDF "failed" the comparison, and v1 turned that into an exception. In Sentry the tool spans went red: 8 tool errors across three runs, all of them `verify_pdf`, and the model responded by retrying verification, which is where a chunk of the token burn came from.

**2. No cache, so the same file was extracted over and over.** v1 had no memoisation, and the model kept re-extracting to re-check what it already had. Across the same three PDFs v1 made 16 `extract_text` calls; v2 made 7. The trace waterfall makes it obvious: the same `tool.extract_text` span appears four and five times under one transaction, each one a fresh pdfminer or pypdf pass.

**3. Sentry told me my tool spans were not tool spans.** The first version of the instrumentation created spans named `tool.verify_pdf` with a `gen_ai.tool.name` attribute, and I assumed that was enough. The Agents view disagreed: a banner said "You're sending LLM calls only — no agent or tool spans yet", the Agent Runs tile stayed empty, and only the model calls showed up. The spans were arriving, they just were not classified. The fix was to send the attributes Sentry actually reads: `sentry.op: gen_ai.execute_tool` and `gen_ai.operation.name: execute_tool` on every tool span, and `gen_ai.invoke_agent` plus `gen_ai.agent.name` on the run span. After that the Agents view showed one agent run, eight tool calls with a per-tool breakdown, and the cost per model. This is the single most useful thing the traces taught me, because nothing in my own logs would ever have shown it.

**4. `diagnose_text` misdiagnosed.** v1 treated "presentation forms are present" as proof that the line was in visual order. That is true for pdfminer and false for pypdf, which keeps logical order while still returning presentation forms. So the agent confidently declared pypdf "reversed" on a file where pypdf was fine, and on another run rebuilt a PDF from text it had already misjudged.

### How I fixed it

`v2` changes four things, one per defect:

- `verify_pdf` now normalises both sides before comparing (NFKC, strip bidi controls, collapse whitespace) and returns a per-engine verdict instead of raising.
- Extraction is cached on `(pdf, engine)`, so a repeat call costs nothing and shows up as `cached: true` in the span result.
- `diagnose_text` refuses to judge a single string and points the agent at a new `compare_engines` tool, which extracts with all four engines, groups the normalised results, and reports the majority and the outliers. The model decides from the cross-engine picture rather than from one string in isolation.
- Every tool span now carries `gen_ai.operation.name` and `sentry.op`, so Sentry classifies it as a real tool call and the Agents dashboard can break the run down by tool.

Same three PDFs, before and after:

| | v1 (buggy) | v2 (fixed) |
| --- | --- | --- |
| tool errors | 7 | 0 |
| extract_text calls | 16 | 9 |
| tool calls, total | 40 | 26 |
| tokens | 39,194 | 30,586 |
| wall time | 71.1s | 77.2s |

Tokens fell 22%, tool calls fell 35%, extraction calls fell 44%, and the error class disappeared. Wall time went slightly up, from 71s to 77s across the three runs, and I am not going to dress that up: v2 spends a little more time comparing engines, and the win here is correctness and waste, not speed.

## Traces and Screenshots

Four screenshots, all from the same Sentry project.

**1. The Agents dashboard after the instrumentation fix.** One agent run, eight tool calls broken down per tool, and the cost per model.

![Sentry Agents dashboard](SHOT_AGENTS)

**2. A v2 trace, waterfall view.** `invoke_agent ArabicPDFDoctor` at the root, `gen_ai.chat` spans for each model turn with the raw `http.client` POST nested inside, and `gen_ai.execute_tool` spans between them. The pdftotext call carries its `subprocess` children, which is where the 27–41ms of real tool time lives.

![Sentry trace waterfall](SHOT_WATERFALL)

**3. A v1 trace, same view.** This is the one that showed the verifier raising: the trace carries an issue badge, and the `execute_tool verify_pdf` span is red.

![Sentry trace with tool errors](SHOT_V1)

**4. LLM Calls.** Grouped by `gen_ai.response.model`, with token counts and the cost column.

![Sentry LLM calls](SHOT_LLM)

## Bonus

Two things from the bonus list, both real:

- **Broken tool calls.** The v1 verifier's failures were invisible in the agent's own logs; the run "completed" and printed a report. Only the red spans in Sentry showed that verification had raised 7 times across three runs and that the model was retrying it.
- **Wasted tokens.** 16 extractions of three files is the kind of waste that never shows up in a token total you glance at. Grouping the trace by `gen_ai.tool.name` and counting `extract_text` spans is what made it obvious, and the fix was six lines of caching.
- **The Agents dashboard earned its keep twice.** It is what caught the missing `gen_ai.operation.name` in the first place, and after the fix its per-tool breakdown is how I confirmed the caching actually removed the repeat extractions rather than just moving them.

## Note on AI assistance

This project was built with AI assistance and the agent itself runs on a hosted model; the DEV post is marked accordingly. The measurements above are from real runs against the Gemini API and a real Sentry project, not from a mock.
