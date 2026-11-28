"""Command line: python -m turbotwin {generate,train,evaluate,serve,all}"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .evaluation import accuracy, make_plots, policy_replay
from .models import TwinModel
from .physical import load_cmapss_txt, run_to_failure, save_cmapss_txt, truncate_for_test

ROOT = Path(__file__).resolve().parent.parent
DATA, MODELS, REPORTS = ROOT / "data", ROOT / "models", ROOT / "reports"
BUNDLE = MODELS / "turbotwin_model.npz"


def cmd_generate(args) -> None:
    DATA.mkdir(exist_ok=True)
    train = run_to_failure(args.train_engines, seed=args.seed)
    test_full = run_to_failure(args.test_engines, seed=args.seed + 1000)
    test_rows, test_rul = truncate_for_test(test_full, seed=args.seed + 2000)
    save_cmapss_txt(DATA / "train_SIM.txt", train)
    save_cmapss_txt(DATA / "test_full_SIM.txt", test_full)
    save_cmapss_txt(DATA / "test_SIM.txt", test_rows)
    np.savetxt(DATA / "RUL_SIM.txt", test_rul, fmt="%d")
    print(f"generated {args.train_engines} training and {args.test_engines} test engines in {DATA}")


def cmd_train(args) -> None:
    from .training import train
    arr = load_cmapss_txt(args.train or DATA / "train_SIM.txt")
    model, metrics = train(arr, seed=args.seed, n_models=args.models)
    MODELS.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    model.save(BUNDLE)
    (REPORTS / "train_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"saved {BUNDLE.relative_to(ROOT)}")


def cmd_evaluate(args) -> None:
    model = TwinModel.load(BUNDLE)
    test_rows = load_cmapss_txt(args.test or DATA / "test_SIM.txt")
    test_rul = np.loadtxt(args.rul or DATA / "RUL_SIM.txt")
    acc = accuracy(model, test_rows, test_rul)
    report = {"accuracy": {k: v for k, v in acc.items() if not k.startswith("_")}}
    print(json.dumps(report["accuracy"], indent=2))
    full_path = DATA / "test_full_SIM.txt"
    if args.test is None and full_path.exists():
        fleet = load_cmapss_txt(full_path)
        policy = policy_replay(model, fleet, fixed_interval=model.meta["life_p05"])
        report["maintenance_policy"] = policy
        print(json.dumps(policy, indent=2))
        report["plots"] = make_plots(model, acc, fleet, policy, REPORTS)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "eval_metrics.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {REPORTS.relative_to(ROOT) / 'eval_metrics.json'}")


def cmd_serve(args) -> None:
    from .server import serve
    from .service import TwinService
    if not BUNDLE.exists():
        raise SystemExit("No trained model yet: run  python -m turbotwin all")
    serve(TwinService(TwinModel.load(BUNDLE), n_engines=args.engines, speed=args.speed),
          host=args.host, port=args.port)


def main() -> None:
    p = argparse.ArgumentParser(prog="turbotwin", description="Turbofan engine predictive-maintenance digital twin")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="simulate run-to-failure training and test fleets")
    g.add_argument("--train-engines", type=int, default=100)
    g.add_argument("--test-engines", type=int, default=100)
    g.add_argument("--seed", type=int, default=7)
    t = sub.add_parser("train", help="train the RUL models")
    t.add_argument("--train", help="C-MAPSS-format training file (default: simulated data)")
    t.add_argument("--models", type=int, default=5)
    t.add_argument("--seed", type=int, default=0)
    e = sub.add_parser("evaluate", help="score the model on unseen engines")
    e.add_argument("--test", help="C-MAPSS-format test file, e.g. test_FD001.txt")
    e.add_argument("--rul", help="matching RUL file, e.g. RUL_FD001.txt")
    s = sub.add_parser("serve", help="run the live twin and dashboard")
    s.add_argument("--engines", type=int, default=6)
    s.add_argument("--speed", type=float, default=2.0, help="flight cycles per second")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8050)
    a = sub.add_parser("all", help="generate + train + evaluate")
    a.add_argument("--seed", type=int, default=7)
    args = p.parse_args()

    if args.cmd == "all":
        cmd_generate(argparse.Namespace(train_engines=100, test_engines=100, seed=args.seed))
        cmd_train(argparse.Namespace(train=None, models=5, seed=0))
        cmd_evaluate(argparse.Namespace(test=None, rul=None))
    else:
        {"generate": cmd_generate, "train": cmd_train, "evaluate": cmd_evaluate, "serve": cmd_serve}[args.cmd](args)


if __name__ == "__main__":
    main()
