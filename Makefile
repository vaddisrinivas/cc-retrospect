PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: test privacy lint format smoke install dev clean help

test:
	.venv/bin/python -m pytest tests/ -v --tb=short

privacy:
	.venv/bin/python -m pytest tests/test_no_private.py -v --tb=short

lint:
	.venv/bin/ruff check cc_retrospect/ scripts/ tests/
	.venv/bin/pyright --pythonpath ./.venv/bin/python cc_retrospect/ scripts/

format:
	.venv/bin/ruff format cc_retrospect/ scripts/ tests/

smoke:
	$(PY) scripts/dispatch.py status
	$(PY) scripts/dispatch.py config

install:
	uv pip install -e . || pip install -e .

dev:
	uv pip install -e ".[test]" || pip install -e ".[test]"
	pre-commit install

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache/ .ruff_cache/ build/ dist/ *.egg-info/

help:
	@echo "cc-retrospect development targets:"
	@echo "  make test       - run pytest (repo venv)"
	@echo "  make privacy    - fail on personal names, home paths, private IPs in the repo"
	@echo "  make lint       - run ruff + pyright"
	@echo "  make format     - format code with ruff"
	@echo "  make smoke      - quick sanity check"
	@echo "  make install    - install package"
	@echo "  make dev        - install dev deps + pre-commit hook"
	@echo "  make clean      - remove cache/build artifacts"
	@echo "  make help       - show this message"
