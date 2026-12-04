COMPOSE = docker compose
GPU     = -f docker-compose.yml -f docker-compose.gpu.yml

.PHONY: up up-gpu offline down logs status rules reseed retry reseed-offline test loadtest clean

up:            ## build and start everything (real data where reachable, synthetic otherwise)
	$(COMPOSE) up -d --build
	@echo "\nApp: http://127.0.0.1:$${WEB_PORT:-8380}   API docs: http://127.0.0.1:$${API_PORT:-8381}/api/docs"
	@echo "Follow the data pipeline with: make logs"

up-gpu:        ## same, with the CUDA-enabled ETL image
	$(COMPOSE) $(GPU) up -d --build

offline:       ## start without any downloads (all real-source datasets synthetic)
	GEO_OFFLINE=1 $(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f etl api

status:        ## provenance of every dataset
	$(COMPOSE) run --rm etl status

rules:         ## recompute buffers, distances and scores after pushing data
	$(COMPOSE) run --rm etl rules

reseed:        ## rebuild all data from scratch
	$(COMPOSE) run --rm etl bootstrap --force

retry:         ## redo failed/synthetic datasets, keep the ones already loaded from real sources
	$(COMPOSE) run --rm etl bootstrap --retry

reseed-offline:
	$(COMPOSE) run --rm etl bootstrap --force --offline

test:          ## API integration tests + ETL unit tests (needs the stack running and data loaded)
	$(COMPOSE) run --rm --no-deps --user root api sh -c "pip install -q pytest httpx && python -m pytest -q tests"
	$(COMPOSE) run --rm --no-deps --entrypoint sh etl -c "pip install -q pytest && python -m pytest -q tests"

loadtest:      ## concurrent load against the running API
	python3 scripts/loadtest.py --base http://localhost:$${API_PORT:-8000} --concurrency 64 --requests 800

clean:         ## remove containers AND data volumes
	$(COMPOSE) down -v
