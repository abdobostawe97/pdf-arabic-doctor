"""The agent loop: manual function calling so every tool call gets its own span."""
import json
import os
import time

import sentry_sdk
from google import genai
from google.genai import types

from . import tools

MODELS = [m for m in os.environ.get("GEMINI_MODELS", "gemini-flash-lite-latest,gemini-helium,gemini-4-hydrogen").split(",") if m]
MODEL = MODELS[0]

SYSTEM = """You are the Arabic PDF Doctor. A PDF of Arabic text is handed to you.
Your job: find out whether its text extracts correctly, and if it does not, repair it.

Rules:
- Extractors disagree. Never trust a single engine's output.
- Extract, compare, diagnose, fix, then verify. Verification is the only thing
  that proves the repair worked.
- The correct output is the text as a human reads it: base Arabic letters,
  logical order, numbers where a reader sees them.
- Be brief. Two sentences per step at most."""

TASK = """PDF: {pdf}
Target case: {case}

Diagnose this PDF, repair the text if needed, and verify the repair. Then call
finish with a short report: which engine was wrong, what you changed, and
whether verification passed."""


def _schema(props, required):
    return types.Schema(type="OBJECT", properties={k: types.Schema(**v) for k, v in props.items()},
                        required=required)


DECLS = [
    types.FunctionDeclaration(name="list_engines", description="List the available text extractors.",
                              parameters=_schema({}, [])),
    types.FunctionDeclaration(name="extract_text", description="Extract text from the PDF with one engine.",
                              parameters=_schema({"pdf_path": {"type": "STRING"},
                                                  "engine": {"type": "STRING"}}, ["pdf_path", "engine"])),
    types.FunctionDeclaration(name="diagnose_text", description="Judge whether one extracted string is broken.",
                              parameters=_schema({"text": {"type": "STRING"}}, ["text"])),
    types.FunctionDeclaration(name="compare_engines", description="Extract with every engine and group the results.",
                              parameters=_schema({"pdf_path": {"type": "STRING"}}, ["pdf_path"])),
    types.FunctionDeclaration(name="apply_fix", description="Apply a repair strategy to a string.",
                              parameters=_schema({"text": {"type": "STRING"},
                                                  "strategy": {"type": "STRING",
                                                               "description": "nfkc | strip_controls | reverse_lines | none"}},
                                                 ["text", "strategy"])),
    types.FunctionDeclaration(name="rebuild_pdf", description="Write a corrected PDF from fixed text.",
                              parameters=_schema({"text": {"type": "STRING"},
                                                  "name": {"type": "STRING"}}, ["text", "name"])),
    types.FunctionDeclaration(name="verify_pdf", description="Check that a PDF extracts to the expected text.",
                              parameters=_schema({"pdf_path": {"type": "STRING"},
                                                  "expected": {"type": "STRING"}}, ["pdf_path", "expected"])),
    types.FunctionDeclaration(name="finish", description="Return the final report and stop.",
                              parameters=_schema({"report": {"type": "STRING"}}, ["report"])),
]

V1_DECLS = [d for d in DECLS if d.name != "compare_engines"]
TOOL = types.Tool(function_declarations=DECLS)
V1_TOOL = types.Tool(function_declarations=V1_DECLS)
CONFIG = types.GenerateContentConfig(system_instruction=SYSTEM, tools=[TOOL], temperature=0)
V1_CONFIG = types.GenerateContentConfig(system_instruction=SYSTEM, tools=[V1_TOOL], temperature=0)


def _generate(client, contents, config=None, tries=3):
    """Free tier returns 503 on demand spikes; retry, then fall back to the next model."""
    last = None
    for model in MODELS:
        for attempt in range(tries):
            try:
                return client.models.generate_content(model=model, contents=contents, config=config or CONFIG), model
            except Exception as exc:
                last = exc
                text = str(exc)
                if "429" in text or "RESOURCE_EXHAUSTED" in text:
                    time.sleep(12 * (attempt + 1))
                    continue
                if "503" not in text and "UNAVAILABLE" not in text:
                    raise
                time.sleep(1.5 * (attempt + 1))
    raise last


def _execute(name, args):
    fn, _ = tools.REGISTRY[name]
    return tools._call(name, args, fn)


def run(pdf_path, case="", mode="v2", max_steps=10, api_key=None):
    tools.MODE = mode
    cfg = V1_CONFIG if mode == "v1" else CONFIG
    tools.reset_stats()
    client = genai.Client(api_key=api_key or os.environ["GEMINI_API_KEY"],
                          http_options=types.HttpOptions(timeout=60000, api_version="v1beta"))
    contents = [types.Content(role="user",
                              parts=[types.Part(text=TASK.format(pdf=pdf_path, case=case))])]
    prompt_tokens = output_tokens = 0
    model_used = MODEL
    started = time.time()
    steps = 0
    report = None
    error = None
    with sentry_sdk.start_span(name="invoke_agent ArabicPDFDoctor",
                               attributes={"sentry.op": "gen_ai.invoke_agent",
                                           "gen_ai.operation.name": "invoke_agent",
                                           "gen_ai.agent.name": f"ArabicPDFDoctor ({mode})",
                                           "agent.version": mode,
                                           "agent.case": case or "unknown"}) as span:
        try:
            while steps < max_steps:
                steps += 1
                resp, used_model = _generate(client, contents, cfg)
                model_used = used_model
                if resp.usage_metadata:
                    prompt_tokens += resp.usage_metadata.prompt_token_count or 0
                    output_tokens += resp.usage_metadata.candidates_token_count or 0
                calls = resp.function_calls or []
                if not calls:
                    report = resp.text
                    break
                contents.append(resp.candidates[0].content)
                parts = []
                for call in calls:
                    args = dict(call.args or {})
                    if call.name == "finish":
                        report = args.get("report", "")
                        parts.append(types.Part.from_function_response(
                            name="finish", response={"ok": True}))
                        continue
                    try:
                        result = _execute(call.name, args)
                    except Exception as exc:
                        result = {"error": f"{type(exc).__name__}: {exc}"}
                    parts.append(types.Part.from_function_response(
                        name=call.name, response={"result": result}))
                contents.append(types.Content(role="user", parts=parts))
                if report is not None:
                    break
            if report is None:
                contents.append(types.Content(role="user", parts=[types.Part(
                    text="Stop calling tools. Call finish now with your report.")]))
                resp, model_used = _generate(client, contents, cfg)
                if resp.usage_metadata:
                    prompt_tokens += resp.usage_metadata.prompt_token_count or 0
                    output_tokens += resp.usage_metadata.candidates_token_count or 0
                calls = resp.function_calls or []
                if calls and calls[0].name == "finish":
                    report = dict(calls[0].args or {}).get("report", "")
                else:
                    report = resp.text
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            sentry_sdk.capture_exception(exc)
    elapsed = time.time() - started
    return {
        "case": case,
        "mode": mode,
        "model": model_used,
        "report": report,
        "error": error,
        "steps": steps,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "total_tokens": prompt_tokens + output_tokens,
        "seconds": round(elapsed, 2),
        "tools": tools.stats(),
    }
