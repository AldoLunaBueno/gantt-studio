# Gantt Studio

Editor web interactivo y ligero de cronogramas (`.gan` XML) con compilación automática a **LaTeX (`pgfgantt` + tabla EDT en escala semanal)**, visor PDF integrado y exportación a **Microsoft Project (`.xml`)**.

Empaquetado en una única imagen Docker (`ghcr.io/aldolunabueno/gantt-studio:latest`) que incluye **Python 3 + TinyTeX**, compatible también con **LaTeX Workshop**.

## Uso en cualquier proyecto (Forma A — solo `Makefile` + Docker)

En la carpeta donde vivan tus archivos `*.gan` (y opcionalmente tu `.tex`):

```makefile
GANTT_IMAGE := ghcr.io/aldolunabueno/gantt-studio:latest

studio:
	docker run --rm -p 127.0.0.1:8765:8765 -u $$(id -u):$$(id -g) -v "$$(CURDIR):/workspace" $(GANTT_IMAGE)

tex:
	docker run --rm -u $$(id -u):$$(id -g) -v "$$(CURDIR):/workspace" $(GANTT_IMAGE) \
		gan2latex mi_plan.gan --out-dir build

pdf: tex
	docker run --rm -u $$(id -u):$$(id -g) -v "$$(CURDIR):/workspace" $(GANTT_IMAGE) \
		latexmk -pdf -interaction=nonstopmode -outdir=build mi_documento.tex
```

## Despliegue Zero-Git en VPS con Watchtower

Copia únicamente `docker-compose.yml` a tu servidor y crea la carpeta `./data` con tus archivos `*.gan`:

```bash
docker compose up -d
```

Watchtower revisará `ghcr.io` cada 5 minutos (`WATCHTOWER_POLL_INTERVAL=300`) y actualizará **únicamente** los contenedores etiquetados con `com.centurylinklabs.watchtower.enable=true`.
