.DEFAULT_GOAL := help

PYTHON ?= python3
RUFF ?= ruff
COMPOSE := docker compose -f deploy/compose.yml
COMPOSE_GPU := $(COMPOSE) -f deploy/compose.gpu.yml
COMPOSE_DEMO := $(COMPOSE) -f deploy/compose.demo.yml -p visionguard-demo

.PHONY: help setup lint format test test-unit up up-gpu down logs models run demo demo-down build-ai

help: ## Show available commands.
	@awk 'BEGIN {FS = ":.*## "; print "VisionGuard commands"} /^[a-z-]+:.*## / {printf "  %-12s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Install both Python services and the web dependencies.
	$(PYTHON) -m pip install -e 'services/ai-engine[dev]' -e 'services/api[dev]'
	npm --prefix services/web ci

lint: ## Lint the Python services, research code, and web app.
	$(RUFF) check services research scripts
	npm --prefix services/web run lint

format: ## Format Python code in both services.
	$(RUFF) format services

test: ## Run the AI engine and API test suites.
	$(PYTHON) -m pytest -c services/ai-engine/pyproject.toml services/ai-engine/tests
	$(PYTHON) -m pytest -c services/api/pyproject.toml services/api/tests

test-unit: ## Run the Python unit tests in both services.
	$(PYTHON) -m pytest -c services/ai-engine/pyproject.toml services/ai-engine/tests/unit
	$(PYTHON) -m pytest -c services/api/pyproject.toml services/api/tests/unit

up: ## Build and start PostgreSQL, Adminer, the API, and the web app.
	$(COMPOSE) up -d --build

up-gpu: ## Start the Compose stack with GPU-backed Triton.
	$(COMPOSE_GPU) up -d --build

demo: ## Build and start the simulated factory demo.
	$(COMPOSE_DEMO) up -d --build

demo-down: ## Stop the simulated factory demo.
	$(COMPOSE_DEMO) down

build-ai: ## Build the CPU AI engine image.
	$(COMPOSE_DEMO) build ai-engine

down: ## Stop the base and GPU stack.
	$(COMPOSE_GPU) --profile engine down

logs: ## Follow Compose service logs.
	$(COMPOSE_GPU) logs -f

models: ## Prepare Triton models. Pass downloader flags with MODEL_ARGS.
	scripts/download_models.sh $(MODEL_ARGS)

run: ## Run the host AI engine. Pass camera and pipeline flags with ARGS.
	$(PYTHON) -m visionguard_ai run $(ARGS)
