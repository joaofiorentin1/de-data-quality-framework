"""Command-line entrypoint for dq_framework.

Usage:
    python -m dq_framework validate --config configs/orders_checks.yaml
    python -m dq_framework validate --config configs/orders_checks.yaml --output reports/orders
    python -m dq_framework validate --config configs/*.yaml            # via shell glob
    python -m dq_framework validate --config configs/orders_checks.yaml --fail-on warning

Exit codes (suitable for gating a CI job or an Airflow/dbt pipeline step):
    0 -> all datasets passed
    1 -> at least one dataset had only warning/info-level failures
    2 -> at least one dataset had a critical failure
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from dq_framework.config import load_config
from dq_framework.engine import DataQualityEngine
from dq_framework.models import DatasetReport
from dq_framework.report import emit_alert_log, to_markdown, write_reports

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("dq_framework.cli")

_FAIL_ON_THRESHOLD = {"critical": 2, "warning": 1, "info": 1, "none": 0}


def _run_validate(args: argparse.Namespace) -> int:
    config_paths = [Path(p) for p in args.config]
    missing = [p for p in config_paths if not p.exists()]
    if missing:
        logger.error("Config file(s) not found: %s", ", ".join(str(p) for p in missing))
        return 2

    worst_exit_code = 0
    reports: list[DatasetReport] = []

    for config_path in config_paths:
        config = load_config(config_path)
        engine = DataQualityEngine(config)
        report = engine.run()
        reports.append(report)

        emit_alert_log(report)

        if args.output:
            out_dir = (
                Path(args.output)
                if len(config_paths) == 1
                else Path(args.output) / config.dataset
            )
            paths = write_reports(report, out_dir)
            logger.info("Report written to %s", paths["json"].parent)

        print(f"\n{'=' * 70}")
        print(to_markdown(report))

        worst_exit_code = max(worst_exit_code, report.exit_code())

    effective_threshold = _FAIL_ON_THRESHOLD.get(args.fail_on, 2)
    final_exit_code = worst_exit_code if worst_exit_code >= effective_threshold else 0

    print(f"{'=' * 70}")
    print(
        f"dq_framework: {len(reports)} dataset(s) validated. "
        f"Worst result exit code={worst_exit_code}, fail-on='{args.fail_on}' "
        f"-> final exit code={final_exit_code}"
    )
    return final_exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dq_framework",
        description="Lightweight data quality validation & observability framework.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate", help="Validate one or more datasets against their configs."
    )
    validate.add_argument(
        "--config",
        nargs="+",
        required=True,
        help="Path(s) to dataset validation config YAML file(s).",
    )
    validate.add_argument(
        "--output",
        default=None,
        help="Directory to write JSON/Markdown/HTML reports to.",
    )
    validate.add_argument(
        "--fail-on",
        choices=["critical", "warning", "none"],
        default="critical",
        help="Minimum failure severity that should produce a non-zero exit code "
        "(default: critical). Use 'none' to always exit 0 (report-only mode).",
    )
    validate.set_defaults(func=_run_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
