PY ?= python3
export PYTHONPATH := src

.PHONY: install test test-full reproduce verify figures demo lint clean

install:
	$(PY) -m pip install -e ".[plot,dev]"

test:
	$(PY) -m pytest -q

test-full:
	RACA_FULL=1 $(PY) -m pytest -q

reproduce:
	$(PY) -m raca run all --out results

verify:
	$(PY) -m raca verify --strict --out results

figures:
	$(PY) -m raca figures --results results --out figures

demo:
	$(PY) -m raca demo

lint:
	$(PY) -m ruff check .
	$(PY) -m mypy src

clean:
	rm -rf results figures .pytest_cache build dist src/*.egg-info
	find . -name __pycache__ -type d -exec rm -rf {} +
