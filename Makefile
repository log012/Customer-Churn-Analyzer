.PHONY: dev test lint migrate

# Brings up Postgres only - backend (uvicorn) and frontend (vite) are meant
# to run in their own terminals with visible logs during dev, not
# backgrounded silently by one target.
dev:
	docker compose up -d
	@echo "Postgres is up. Now, in separate terminals:"
	@echo "  cd backend && uvicorn app.main:app --reload"
	@echo "  cd frontend && npm run dev"

test:
	cd backend && python -m pytest tests

lint:
	cd frontend && npm run lint

migrate:
	cd backend && alembic upgrade head
