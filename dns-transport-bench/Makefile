# Lab shortcuts. Run `make` (or `make help`) to see the targets.
.PHONY: help certs build up down restart logs ps smoke test shell clean

help:             ## list these targets
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk -F':.*##' '{printf "  %-10s %s\n", $$1, $$2}'

certs:            ## generate lab CA + server certs
	./scripts/gen-certs.sh

build: certs      ## build all images
	docker compose build

up: certs         ## start the lab
	docker compose up -d --build

down:             ## stop the lab
	docker compose down

restart: down up

logs:             ## follow logs (make logs s=resolver-dot)
	docker compose logs -f $(s)

ps:
	docker compose ps

smoke:            ## query every transport once (needs the stack up)
	./scripts/smoke-test.sh

test:             ## dataset cleaner unit tests (no Docker needed)
	python3 -m unittest -v tests.test_dataset

shell:            ## shell in the client container
	docker compose exec client bash

clean:            ## stop and delete generated certs + results
	docker compose down -v
	rm -f certs/*.crt certs/*.key certs/*.srl
	find results -type f ! -name .gitkeep ! -path 'results/reference/*' -delete
