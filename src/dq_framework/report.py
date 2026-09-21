"""Renders a DatasetReport into JSON, Markdown, and HTML artifacts."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from jinja2 import Template

from dq_framework.models import DatasetReport, Severity

logger = logging.getLogger("dq_framework")

_SEVERITY_ICON = {
    Severity.CRITICAL: "\U0001f534",  # red circle
    Severity.WARNING: "\U0001f7e1",  # yellow circle
    Severity.INFO: "\U0001f535",  # blue circle
}

_HTML_TEMPLATE = Template("""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Data Quality Report - {{ report.dataset }}</title>
<style>
  body { font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif; margin: 2rem; color: #1a1a1a; background: #fafafa; }
  h1 { margin-bottom: 0; }
  .subtitle { color: #666; margin-top: .25rem; }
  .badge { display: inline-block; padding: .25rem .6rem; border-radius: .35rem; font-weight: 600; color: white; }
  .badge.pass { background: #2e7d32; }
  .badge.fail { background: #c62828; }
  table { border-collapse: collapse; width: 100%; margin-top: 1rem; background: white; }
  th, td { border: 1px solid #ddd; padding: .5rem .75rem; text-align: left; font-size: .9rem; }
  th { background: #f0f0f0; }
  tr.critical { background: #fdecea; }
  tr.warning { background: #fff8e1; }
  tr.passed { background: #f1f8f1; }
  .examples { font-family: monospace; font-size: .8rem; color: #444; white-space: pre-wrap; }
  .summary-grid { display: flex; gap: 1rem; margin-top: 1rem; flex-wrap: wrap; }
  .summary-card { background: white; border: 1px solid #ddd; border-radius: .5rem; padding: 1rem 1.5rem; min-width: 140px; }
  .summary-card .value { font-size: 1.6rem; font-weight: 700; }
  .summary-card .label { color: #666; font-size: .85rem; }
</style>
</head>
<body>
  <h1>Data Quality Report</h1>
  <p class="subtitle">Dataset: <strong>{{ report.dataset }}</strong> &middot; Source: {{ report.source }}
     &middot; Generated: {{ report.generated_at }}</p>
  <span class="badge {{ 'pass' if report.passed else 'fail' }}">
    {{ 'PASSED' if report.passed else 'FAILED (critical issues)' }}
  </span>

  <div class="summary-grid">
    <div class="summary-card"><div class="value">{{ report.row_count }}</div><div class="label">Rows</div></div>
    <div class="summary-card"><div class="value">{{ report.total_checks }}</div><div class="label">Checks run</div></div>
    <div class="summary-card"><div class="value">{{ report.passed_checks }}</div><div class="label">Passed</div></div>
    <div class="summary-card"><div class="value">{{ report.critical_failures|length }}</div><div class="label">Critical</div></div>
    <div class="summary-card"><div class="value">{{ report.warning_failures|length }}</div><div class="label">Warnings</div></div>
  </div>

  <table>
    <thead>
      <tr><th>Status</th><th>Check</th><th>Column</th><th>Severity</th><th>Failed / Total</th><th>Message</th><th>Examples</th></tr>
    </thead>
    <tbody>
    {% for r in report.results %}
      <tr class="{{ 'passed' if r.passed else r.severity.value }}">
        <td>{{ '✅' if r.passed else '❌' }}</td>
        <td>{{ r.check_name }}</td>
        <td>{{ r.column or '-' }}</td>
        <td>{{ r.severity.value }}</td>
        <td>{{ r.failed_rows }} / {{ r.total_rows }} ({{ (r.failure_rate * 100) | round(2) }}%)</td>
        <td>{{ r.message }}</td>
        <td class="examples">{% if r.examples %}{{ r.examples[:3] }}{% endif %}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
</body>
</html>
""")


def to_json(report: DatasetReport) -> str:
    return json.dumps(report.to_dict(), indent=2, default=str)


def to_markdown(report: DatasetReport) -> str:
    lines: list[str] = []
    status = "PASSED" if report.passed else "FAILED (critical issues present)"
    lines.append(f"# Data Quality Report: `{report.dataset}`")
    lines.append("")
    lines.append(f"- **Source**: `{report.source}`")
    lines.append(f"- **Generated at**: {report.generated_at}")
    lines.append(
        f"- **Row count**: {report.row_count}  |  **Column count**: {report.column_count}"
    )
    lines.append(f"- **Overall status**: **{status}**")
    lines.append(
        f"- **Checks**: {report.total_checks} total, {report.passed_checks} passed, "
        f"{report.failed_checks} failed"
    )
    lines.append(
        f"- **Failures by severity**: "
        f"{len(report.critical_failures)} critical, "
        f"{len(report.warning_failures)} warning, "
        f"{len(report.info_failures)} info"
    )
    lines.append("")
    lines.append("## Check Results")
    lines.append("")
    lines.append(
        "| Status | Check | Column | Severity | Failed/Total | Failure % | Message |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    for r in report.results:
        icon = "PASS" if r.passed else f"FAIL {_SEVERITY_ICON.get(r.severity, '')}"
        lines.append(
            f"| {icon} | `{r.check_name}` | {r.column or '-'} | {r.severity.value} | "
            f"{r.failed_rows}/{r.total_rows} | {r.failure_rate * 100:.2f}% | {r.message} |"
        )

    failing = [r for r in report.results if not r.passed and r.examples]
    if failing:
        lines.append("")
        lines.append("## Sample Failing Rows")
        for r in failing:
            lines.append("")
            lines.append(f"**{r.check_name}** ({r.severity.value}):")
            lines.append("```json")
            lines.append(json.dumps(r.examples, indent=2, default=str))
            lines.append("```")

    return "\n".join(lines) + "\n"


def to_html(report: DatasetReport) -> str:
    return _HTML_TEMPLATE.render(report=report)


def write_reports(report: DatasetReport, output_dir: str | Path) -> dict[str, Path]:
    """Write json/md/html versions of the report to `output_dir`. Returns their paths."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "json": output_dir / "report.json",
        "markdown": output_dir / "report.md",
        "html": output_dir / "report.html",
    }
    paths["json"].write_text(to_json(report), encoding="utf-8")
    paths["markdown"].write_text(to_markdown(report), encoding="utf-8")
    paths["html"].write_text(to_html(report), encoding="utf-8")
    return paths


def emit_alert_log(report: DatasetReport) -> None:
    """Simulate alerting: log a clear, actionable message summarizing the run.

    No external paging/Slack/email integration is wired up here (out of
    scope for this portfolio project -- see README "Design Decisions"), but
    this is the natural seam where such an integration would plug in: swap
    this function's body for a call to your alerting provider of choice.
    """
    if report.critical_failures:
        logger.error(
            "DQ ALERT [%s]: %d CRITICAL check(s) failed out of %d "
            "(dataset=%s, source=%s). Pipeline should be gated.",
            report.dataset,
            len(report.critical_failures),
            report.total_checks,
            report.dataset,
            report.source,
        )
        for r in report.critical_failures:
            logger.error("  - CRITICAL %s: %s", r.check_name, r.message)
    elif report.warning_failures:
        logger.warning(
            "DQ WARNING [%s]: %d warning-level check(s) failed out of %d.",
            report.dataset,
            len(report.warning_failures),
            report.total_checks,
        )
        for r in report.warning_failures:
            logger.warning("  - WARNING %s: %s", r.check_name, r.message)
    else:
        logger.info(
            "DQ OK [%s]: all %d check(s) passed.", report.dataset, report.total_checks
        )
