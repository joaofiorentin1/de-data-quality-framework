# dq-framework

A lightweight, dependency-light **data quality validation & observability framework** for
data pipelines — built from scratch to show how you'd catch bad data *before* it propagates
downstream, gate a pipeline on it, and produce a report a human (or an on-call engineer) can
actually read.

It validates a synthetic e-commerce dataset (`customers` / `orders`) that has **deliberately
injected data quality problems**: nulls in required fields, duplicate primary keys,
out-of-range values, broken referential integrity, invalid categorical values, stale data,
and schema drift (a renamed + an unannounced new column in a later batch). The framework
catches all of it, end to end.

## Architecture

```
                 ┌─────────────────────┐
                 │   Data Source(s)    │   CSV today; swap data_loader.py for
                 │  (data/raw/*.csv)   │   Parquet / a warehouse query later
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Data Contract       │   contracts/*.yaml -> Pydantic models
                 │  (schema conformance)│   catches drift: missing/extra/renamed
                 └──────────┬──────────┘   columns, type mismatches
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Checks Engine       │   not_null, unique, in_range,
                 │  (configs/*.yaml)    │   referential_integrity, freshness,
                 │                      │   row_count_within_bounds
                 └──────────┬──────────┘
                            │
                            ▼
                 ┌─────────────────────┐
                 │  Report / Gate       │   JSON + Markdown + HTML report
                 │  (dq_framework.cli)  │   exit code 0/1/2 for CI gating
                 └──────────┬──────────┘   log-based "alert" on critical failure
                            │
                 ┌──────────┴──────────┐
                 ▼                     ▼
           CI / Airflow          Human-readable
           pipeline gate          report (md/html)
```

Data flows one direction, top to bottom: **source → contract validation → checks engine →
report/gate**. Each stage produces structured output the next stage (or a human) can consume;
nothing is a bare boolean.

## What's in the box

| Component | File(s) | Responsibility |
|---|---|---|
| `DataQualityCheck` abstraction | `src/dq_framework/checks.py` | Base class + 7 built-in checks, each returning a structured `CheckResult` (pass/fail, severity, affected row count, examples — never just a bool) |
| Data contracts | `src/dq_framework/contracts.py`, `contracts/*.yaml` | Pydantic-backed schema definitions per dataset; explicit schema-drift detection |
| Config-driven engine | `src/dq_framework/config.py`, `src/dq_framework/engine.py` | Loads a YAML config, wires up the contract + declared checks, runs them, aggregates a `DatasetReport` |
| Reporting | `src/dq_framework/report.py` | Renders JSON / Markdown / HTML reports; emits a log-based "alert" message |
| CLI | `src/dq_framework/cli.py`, `__main__.py` | `python -m dq_framework validate --config ...` — the pipeline-gating entrypoint |
| Sample data + injections | `scripts/generate_sample_data.py` | Deterministic synthetic data generator (Faker, fixed seed) with realistic DQ problems baked in |
| Tests | `tests/` | Unit tests per check type (incl. empty dataset / all-null edge cases) + an integration test against the real injected-bad-data fixtures |
| CI | `.github/workflows/ci.yml` | ruff + pytest, then runs the CLI itself against the sample data and asserts it fails exactly where expected |

## Checks implemented

| Check | Type key | What it catches |
|---|---|---|
| Not null | `not_null` | Required fields with null/missing values |
| Unique | `unique` | Duplicate primary/unique keys |
| In range | `in_range` | Numeric values outside a valid `[min, max]` |
| Referential integrity | `referential_integrity` | Orphaned foreign keys (also reused for categorical "allowed values" validation — see Design Decisions) |
| Freshness | `freshness` | Stale / late-arriving data (most recent timestamp older than an SLA) |
| Row count within bounds | `row_count_within_bounds` | Unexpectedly small/large batches (silent partial loads, dup-loaded batches) |
| Schema conformance | `schema_conformance` | Schema drift: missing columns, unexpected/renamed columns, type mismatches vs. the contract |

Every check returns a `CheckResult` with: `passed`, `severity` (`critical` / `warning` / `info`),
`total_rows`, `failed_rows`, `failure_rate`, a human `message`, and up to 5 concrete failing-row
`examples` — enough to actually debug the failure from the report alone.

## Setup & usage

```bash
# 1. Create a venv and install (editable + dev deps)
make install                 # or: python -m venv .venv && .venv/bin/pip install -e ".[dev]"

# 2. Generate the synthetic sample data (deterministic, seeded)
make data                    # or: .venv/bin/python scripts/generate_sample_data.py

# 3. Lint & test
make lint
make test

# 4. Run the DQ gate against a dataset
make validate-customers      # writes reports/customers/{report.json,report.md,report.html}
make validate-orders
make validate-batch2         # demonstrates schema-drift detection

# Equivalent raw CLI invocation:
.venv/bin/python -m dq_framework validate \
    --config configs/orders_checks.yaml \
    --output reports/orders \
    --fail-on critical         # or: warning | none
```

Exit codes (what a CI job / Airflow `PythonOperator` / dbt post-hook would check):

| Exit code | Meaning |
|---|---|
| `0` | All checks passed |
| `1` | Only warning/info-level failures (non-blocking, but visible) |
| `2` | At least one **critical** failure — pipeline should be gated |

### Example report output (abridged, from `make validate-customers`)

```
# Data Quality Report: `customers`

- Row count: 505  |  Column count: 6
- Overall status: FAILED (critical issues present)
- Checks: 6 total, 3 passed, 3 failed
- Failures by severity: 2 critical, 1 warning, 0 info

| Status | Check                | Column       | Severity | Failed/Total | Failure % |
|--------|----------------------|--------------|----------|---------------|-----------|
| PASS   | schema_conformance    | -            | critical | 0/505         | 0.00%     |
| PASS   | not_null:customer_id  | customer_id  | critical | 0/505         | 0.00%     |
| FAIL   | unique:customer_id    | customer_id  | critical | 10/505        | 1.98%     |
| FAIL   | not_null:email        | email        | warning  | 11/505        | 2.18%     |
| FAIL   | in_range:age          | age          | critical | 6/505         | 1.19%     |
```

...plus a "Sample Failing Rows" section with the actual offending rows as JSON, and a
`report.json` / `report.html` with the same data machine- and human-readable respectively.
Running it also emits a log-based alert, e.g.:

```
ERROR dq_framework: DQ ALERT [customers]: 2 CRITICAL check(s) failed out of 6 ...
ERROR dq_framework:   - CRITICAL unique:customer_id: Column 'customer_id' has 10 row(s) ...
```

## Design Decisions & Trade-offs

**Why build a lightweight framework instead of Great Expectations / dbt tests?**
Great Expectations is the right call for a large org standardizing DQ across many teams — it
brings a huge expectation library, a Data Docs site, and integrations out of the box. For a
portfolio project, though, that scope buries the interesting engineering (the check
abstraction, contract handling, gating logic) under configuration and framework ceremony. A
~600-line hand-rolled engine demonstrates the *design* of a DQ system — the `DataQualityCheck`
abstraction, structured results, severity-based gating, explicit contracts — more clearly than
wiring up someone else's DSL. dbt tests (`unique`, `not_null`, `accepted_values`,
relationship tests) solve the same problem but only for data already inside the warehouse and
modeled in dbt; this framework is meant to run *before* that boundary, e.g. validating a raw
CSV/API extract before it's even loaded.

**Why pandas instead of Polars/Spark?** Portfolio-scale data (thousands to low millions of
rows) doesn't need distributed compute, and pandas keeps the check implementations readable.
The `data_loader.py` boundary is intentionally thin — swapping in Polars, DuckDB, or a
`SELECT` against a warehouse table is a localized change, not a rewrite.

**Why reuse `ReferentialIntegrityCheck` for categorical "allowed values" validation?**
"Is this value a member of an allowed set" is the same operation whether the set comes from
another table's primary key or a static list (`pending, shipped, delivered, ...`). Rather than
add a redundant `allowed_values` check type, `orders_checks.yaml`'s `status` check passes
`ref_values` directly instead of `ref_source`/`ref_column`. One abstraction, two use cases —
though a dedicated `AllowedValuesCheck` would arguably be clearer at larger scale; this is a
conscious trade of DRY vs. discoverability that a real team would revisit.

**Severity model.** Three levels (`critical` / `warning` / `info`) map directly to the CLI's
exit codes (`--fail-on critical|warning|none`). This mirrors how most teams actually operate a
DQ gate: hard-block on data that would corrupt downstream tables (nulls in PKs, broken FKs,
schema drift), but only *surface* softer signals (a slightly stale batch, a few null emails)
without stopping the pipeline.

**How this would plug into a real Airflow/dbt pipeline.** The CLI's exit code is the whole
contract: an Airflow `BashOperator`/`PythonOperator` task running
`dq_framework validate --config ... --fail-on critical` between an `extract` and a `load` task
(or between `stg_` and `mart_` dbt layers) fails the DAG run exactly where a `dbt test` would,
except it can validate data *before* it lands in the warehouse — catching schema drift or
referential breaks from a source API/CSV extract at the earliest possible point, rather than
after a costly load. The JSON report is designed to be pushed to a metadata store (or an
Airflow XCom) for trend tracking across runs; that persistence layer is out of scope here (see
below) but the report shape was designed with it in mind.

**Out of scope (deliberately).** No distributed execution, no persisted historical run
metadata/trend dashboards, no real alerting integration (Slack/PagerDuty/email) — the
`emit_alert_log` function is the seam where that would plug in, but wiring up a real provider
adds an external dependency this repo doesn't need to demonstrate the core engineering. No
column-level statistical profiling (nullability drift over time, distribution shift) — that's
a natural v2 direction (`freshness` and `row_count_within_bounds` are the only "trend-aware"
checks here, and both compare against static config bounds rather than historical baselines).

## Repository layout

```
.
├── contracts/                 # Data contracts (YAML -> pydantic DatasetContract)
├── configs/                   # Per-dataset validation configs (source + contract + checks)
├── data/
│   ├── raw/                   # Generated customers.csv / orders.csv (with injected issues)
│   └── batches/               # A later "batch" with injected schema drift
├── scripts/generate_sample_data.py
├── src/dq_framework/
│   ├── checks.py               # DataQualityCheck abstraction + built-in checks
│   ├── contracts.py             # Contract models + schema conformance
│   ├── config.py                 # YAML config parsing
│   ├── engine.py                  # Orchestrates contract + checks -> DatasetReport
│   ├── data_loader.py               # CSV loading (swap for Parquet/warehouse later)
│   ├── models.py                     # CheckResult / DatasetReport / Severity
│   ├── report.py                      # JSON/Markdown/HTML rendering + alert log
│   └── cli.py                          # `python -m dq_framework validate ...`
├── tests/                     # pytest unit + integration tests
└── .github/workflows/ci.yml   # ruff + pytest + CLI demo run against sample data
```

## License

MIT — see [LICENSE](LICENSE).
