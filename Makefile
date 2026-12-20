.PHONY: dev dev-web lint test openapi-sync smoke evals check perf clean

dev:
	uv run uvicorn inquilino_certo.api.app:app --reload --port 8000

dev-web:
	npm --prefix apps/web run dev

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy .
	uv run lint-imports
	uv run bandit -r src -q
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run lint

test:
	HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 uv run pytest
	npm --prefix apps/web test

openapi-sync:
	uv run python scripts/export_openapi.py
	npm --prefix apps/web run gen:api
	git diff --exit-code openapi.json apps/web/src/api/schema.d.ts

smoke:
	uv run --frozen --no-dev python -c "import inquilino_certo.api.app as m; assert m.app is not None"

evals:
	HF_HUB_OFFLINE=1 uv run python evals/run_evals.py

check: lint test evals smoke

perf:
	k6 run -e BASE_URL=http://127.0.0.1:8000 -e PROFILE=$${PROFILE:-smoke} scripts/k6-load-test.js

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache apps/web/dist dist build coverage .coverage
