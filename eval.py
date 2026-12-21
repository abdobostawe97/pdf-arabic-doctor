"""Run the case set and append one JSON line per run to results.jsonl."""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run import load_env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["v1", "v2"])
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", default="results.jsonl")
    ap.add_argument("--no-sentry", action="store_true")
    args = ap.parse_args()
    load_env()
    if not args.no_sentry:
        import sentry_sdk
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0,
                        environment="challenge", release=f"pdf-arabic-doctor@{args.mode}",
                        data_collection={"gen_ai": {"inputs": True, "outputs": True}})
    from doctor import samples
    from doctor.agent import run
    pdf = samples.build("samples")[args.case]
    result = run(pdf, case=args.case, mode=args.mode, max_steps=10)
    with open(args.out, "a") as fh:
        fh.write(json.dumps(result, ensure_ascii=False) + "\n")
    print(json.dumps({k: result[k] for k in
                      ("case", "mode", "steps", "total_tokens", "seconds", "error")}))
    print("tools:", result["tools"])
    if not args.no_sentry:
        import sentry_sdk
        sentry_sdk.flush(timeout=8)


if __name__ == "__main__":
    main()
