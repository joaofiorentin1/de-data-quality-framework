.PHONY: venv install lint test data validate-orders validate-customers validate-batch2 validate-all clean

VENV ?= .venv
PYTHON ?= $(VENV)/bin/python
PIP ?= $(VENV)/bin/pip

venv:
	python3 -m venv $(VENV)

install: venv
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev]"

lint:
	$(VENV)/bin/ruff check src tests scripts

test:
	$(VENV)/bin/pytest -v

data:
	$(PYTHON) scripts/generate_sample_data.py

validate-customers:
	$(PYTHON) -m dq_framework validate --config configs/customers_checks.yaml --output reports/customers

validate-orders:
	$(PYTHON) -m dq_framework validate --config configs/orders_checks.yaml --output reports/orders

validate-batch2:
	$(PYTHON) -m dq_framework validate --config configs/orders_batch2_checks.yaml --output reports/orders_batch2

validate-all:
	$(PYTHON) -m dq_framework validate \
		--config configs/customers_checks.yaml configs/orders_checks.yaml \
		--output reports

clean:
	rm -rf $(VENV) reports .pytest_cache .ruff_cache **/__pycache__
