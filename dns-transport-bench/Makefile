.PHONY: certs build up down restart logs ps smoke shell clean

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

smoke:            ## query every transport once
	./scripts/smoke-test.sh

shell:            ## shell in the client container
	docker compose exec client bash

clean:            ## stop and delete generated certs + results
	docker compose down -v
	rm -f certs/*.crt certs/*.key certs/*.srl
	find results -type f ! -name .gitkeep -delete
