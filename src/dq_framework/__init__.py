"""dq_framework: a lightweight data quality validation & observability framework.

Public surface:
    - checks: the DataQualityCheck abstraction and built-in check implementations
    - contracts: dataset/schema contract loading & conformance validation
    - engine: orchestrates contract validation + checks against a dataset
    - report: renders JSON/Markdown/HTML reports and computes the CI exit code
"""

__version__ = "0.1.0"
