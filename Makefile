# On Windows without make, run the commands themselves.
NAME ?= $(shell date +%Y-%m-%d)
MAX_USD ?= 5

.PHONY: demo check eval eval-free report

# Installs everything and opens the web page. Free: fixed steps, no AI.
demo:
	uv sync
	uv run playwright install chromium
	uv run python -m api --open

check:
	uv run ruff check . && uv run mypy && uv run pytest -n auto

# Costs money: stops before it could cost more than MAX_USD.
eval:
	uv run python -m evals.runners.run_suite --name $(NAME) --max-total $(MAX_USD)
	uv run python -m evals.report

# Fixed steps instead of AI. Shows that every task can be solved.
eval-free:
	uv run python -m evals.runners.run_suite --name scripted --scripted --suites forms --max-total 0 --out runs/scripted

report:
	uv run python -m evals.report
