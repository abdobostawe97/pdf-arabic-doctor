"""Streamlit demo: run the Arabic PDF Doctor on a PDF and watch what it does."""
import json
import os

import streamlit as st

st.set_page_config(page_title="Arabic PDF Doctor", page_icon="🩺", layout="wide")

from doctor import samples, textutil  # noqa: E402
from doctor.engines import EXTRACTORS, extract  # noqa: E402

st.title("Arabic PDF Doctor")
st.caption("An agent that finds out which extractor is lying about your Arabic PDF, "
           "repairs the text, and verifies the repair. Traced with Sentry Agent Tracing.")

key = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", "")
os.environ.setdefault("GEMINI_API_KEY", key)
dsn = os.environ.get("SENTRY_DSN") or st.secrets.get("SENTRY_DSN", "")
if dsn:
    import sentry_sdk
    sentry_sdk.init(dsn=dsn, traces_sample_rate=1.0, environment="demo",
                    release="pdf-arabic-doctor@web",
                    data_collection={"gen_ai": {"inputs": True, "outputs": True}})

samples_paths = samples.build("samples")
choice = st.sidebar.radio("Sample", list(samples_paths))
uploaded = st.sidebar.file_uploader("or upload a PDF", type=["pdf"])
pdf_path = samples_paths[choice]
if uploaded is not None:
    pdf_path = os.path.join("samples", "uploaded.pdf")
    open(pdf_path, "wb").write(uploaded.read())

st.subheader("What the four extractors return")
lines = ["| engine | presentation forms | bidi controls | what it returned |",
         "| --- | --- | --- | --- |"]
for name in sorted(EXTRACTORS):
    try:
        text = extract(pdf_path, name)["text"]
        forms = "yes" if textutil.has_presentation_forms(text) else "no"
        controls = "yes" if textutil.has_bidi_controls(text) else "no"
        preview = " ".join(text.split())[:80]
        lines.append(f"| {name} | {forms} | {controls} | {preview} |")
    except Exception as exc:
        lines.append(f"| {name} | ? | ? | error: {exc} |")
st.markdown("\n".join(lines))

if st.button("Run the doctor", type="primary"):
    if not key:
        st.error("No Gemini API key configured.")
        st.stop()
    with st.spinner("Agent running: extract, compare, diagnose, fix, verify..."):
        from doctor.agent import run
        result = run(pdf_path, case=choice, mode="v2", max_steps=10)
    if result.get("error"):
        st.error(result["error"])
    st.markdown("### Agent report")
    st.write(result.get("report") or "(no report)")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Model steps", result["steps"])
    c2.metric("Tokens", result["total_tokens"])
    c3.metric("Tool calls", result["tools"]["tool_calls"])
    c4.metric("Tool errors", result["tools"]["tool_errors"])
    st.caption(f"{result['seconds']}s on {result['model']}. "
               f"Per-tool counts: {json.dumps(result['tools']['by_tool'])}")
