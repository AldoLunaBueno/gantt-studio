IMAGE := ghcr.io/aldolunabueno/gantt-studio:latest

.PHONY: test build run

test:
	pytest -v

build:
	docker build -t $(IMAGE) .
	@docker images $(IMAGE) --format "Imagen lista: {{.Repository}}:{{.Tag}} ({{.Size}})"

run:
	@mkdir -p data
	docker run --rm -p 127.0.0.1:8765:8765 -u $$(id -u):$$(id -g) -v "$$(pwd)/data:/workspace" $(IMAGE)
