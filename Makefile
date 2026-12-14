.PHONY: up down logs migrate test seed seed-demo openapi lint

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f

migrate:
	docker compose exec backend alembic upgrade head

test:
	docker compose exec backend pytest -v

seed:
	docker compose exec backend python -m seed.seed_core

seed-demo:
	docker compose exec backend python -m seed.seed_demo

openapi:
	docker compose exec backend python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > docs/openapi.json

lint:
	docker compose exec frontend npm run lint
