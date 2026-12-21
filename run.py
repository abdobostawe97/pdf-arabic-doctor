"""Run the doctor on one sample case: python run.py --case pure_arabic --mode v1"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def load_env(path=".env.local"):
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="pure_arabic")
    ap.add_argument("--mode", default="v2", choices=["v1", "v2"])
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--no-sentry", action="store_true")
    args = ap.parse_args()
    load_env()
    if not args.no_sentry and os.environ.get("SENTRY_DSN"):
        import sentry_sdk
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0,
                        environment="challenge", release=f"pdf-arabic-doctor@{args.mode}",
                        data_collection={"gen_ai": {"inputs": True, "outputs": True}})
    from doctor import samples
    from doctor.agent import run
    pdf = args.pdf or samples.build("samples")[args.case]
    out = run(pdf, case=args.case, mode=args.mode)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if os.environ.get("SENTRY_DSN"):
        import sentry_sdk
        sentry_sdk.flush(timeout=5)


if __name__ == "__main__":
    main()
