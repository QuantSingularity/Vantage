.PHONY: check verify-packages help env up up-secure up-ci down down-v logs ps bootstrap test test-python test-node lint validate smoke \
        sync-helm helm-install helm-uninstall trigger-alerts

RELEASE ?= vantage
NAMESPACE ?= observability

help:
	@echo "make up | up-secure | up-ci | down | down-v | logs | ps | bootstrap"
	@echo "make check | test | lint | validate | smoke | trigger-alerts"
	@echo "make sync-helm | helm-install FLUENTD_IMAGE=... | helm-uninstall"

env:
	sh scripts/init-env.sh

up: env
	docker compose up -d --build

up-secure: env
	docker compose -f docker-compose.yml -f docker-compose.secure.yml up -d --build

up-ci: env
	docker compose -f docker-compose.yml -f docker-compose.ci.yml up -d --build

down:
	docker compose down

down-v:
	docker compose down -v

logs:
	docker compose logs -f

logs-%:
	docker compose logs -f $*

ps:
	docker compose ps

bootstrap:
	docker compose up es-bootstrap

test-python:
	cd middleware/python && python3 -m venv .venv && . .venv/bin/activate && \
		pip install -q -e ".[test]" && pytest -q

test-node:
	cd middleware/node && npm ci && npm run lint && npm test

test: test-python test-node

lint:
	black --check .
	autoflake --check --recursive --remove-all-unused-imports --exclude .venv,node_modules .
	npx --yes prettier@3.6.2 --check "**/*.{js,ts,json,md,yml,yaml}"

validate:
	sh scripts/validate-configs.sh

smoke:
	python3 scripts/smoke.py

verify-packages:
	sh scripts/verify-packages.sh

check: lint test verify-packages
	shellcheck start.sh scripts/*.sh infra/*/*.sh
	sh scripts/check-versions.sh
	python3 scripts/check-docs.py

sync-helm:
	sh scripts/sync-helm-files.sh

helm-install:
	@test -n "$(FLUENTD_IMAGE)" || (echo "Set FLUENTD_IMAGE to your pushed infra/fluentd image" && exit 1)
	helm upgrade --install $(RELEASE) ./helm --namespace $(NAMESPACE) --create-namespace \
		--set components.fluentd.image=$(FLUENTD_IMAGE) --wait --timeout 10m

helm-uninstall:
	helm uninstall $(RELEASE) --namespace $(NAMESPACE)

trigger-alerts:
	@for i in $$(seq 1 200); do curl -s http://localhost:8080/error >/dev/null; done
	@for i in $$(seq 1 50); do curl -s http://localhost:8080/slow >/dev/null & done; wait
	@echo "Alerts should fire in about 5 minutes: http://localhost:9093"
