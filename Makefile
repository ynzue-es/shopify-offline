# `make check` runs everything, cheapest first. Any red blocks a release.
PY := .venv/bin/python

.PHONY: install dev check lint test mutation e2e run

install:         ## runtime only
	python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt

dev: install     ## everything needed for `make check`
	.venv/bin/pip install -q -r requirements-dev.txt && npm install --silent

check: lint test mutation e2e

lint:            ## ruff (Python) and eslint (JavaScript)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	npx --no-install eslint static

test:            ## unit and integration tests, no network
	$(PY) -m pytest -m "not e2e"

mutation:        ## 100 % of the mutants of core.py must be killed
	$(PY) scripts/mutation.py

e2e:             ## the real page in a real browser
	$(PY) -m pytest -m e2e

run:
	$(PY) app.py
