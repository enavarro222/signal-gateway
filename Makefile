.PHONY: venv lint test quality-scale check run

# Heavy jobs are run through musette-limited when it exists (resource limits).
LIMIT := $(shell command -v musette-limited 2>/dev/null)
PY := .venv/bin/python

venv:
	uv venv --python 3.14 .venv
	uv pip install --python $(PY) -r requirements-dev.txt

lint:
	$(PY) -m ruff format --check custom_components tests
	$(PY) -m ruff check custom_components tests
	$(LIMIT) $(PY) -m mypy

test:
	$(LIMIT) $(PY) -m pytest -q --doctest-modules custom_components/signal_gateway tests --cov=custom_components/signal_gateway --cov-report=term-missing --cov-fail-under=95

quality-scale:
	script/check-quality-scale.sh

check: lint test quality-scale

run:
	$(PY) -m homeassistant -c config --debug
