FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    fontconfig \
    perl \
    python3 \
    wget \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

# Instalar TinyTeX-1 en /opt/TinyTeX (compatible con cualquier UID en docker run -u)
RUN wget -qO- "https://yihui.org/tinytex/install-bin-unix.sh" | sh \
    && rm -rf /root/bin /root/.local/bin \
    && mv /root/.TinyTeX /opt/TinyTeX \
    && ln -s /opt/TinyTeX/bin/*-linux /opt/TinyTeX/bin/current \
    && /opt/TinyTeX/bin/current/tlmgr option sys_bin /usr/local/bin \
    && /opt/TinyTeX/bin/current/tlmgr path add

ENV PATH="/opt/TinyTeX/bin/current:${PATH}" \
    TEXMFVAR="/tmp/texmf-var"

# Paquetes LaTeX mínimos para tablas EDT, pgfgantt semanal y documentos en español
RUN tlmgr option -- autobackup 0 \
    && tlmgr install \
        latexmk \
        pgfgantt \
        pgf \
        xcolor \
        booktabs \
        longtable \
        pdflscape \
        lscape \
        geometry \
        babel \
        babel-spanish \
        hyphen-spanish \
        hyperref \
        colortbl \
        tools \
        graphics \
        fancyhdr \
        titlesec \
        lmodern \
        ec \
        etoolbox \
        multirow \
        caption \
        float \
        microtype \
        xkeyval \
        environ \
        trimspaces \
        bookmark \
        rerunfilecheck \
        tabularx \
    && fmtutil-sys --all >/dev/null 2>&1 || true \
    && chmod -R a+rX /opt/TinyTeX \
    && rm -rf /opt/TinyTeX/tlpkg/backups/* /tmp/*

# Aplicación Gantt Studio + comandos CLI directos en PATH
COPY app /opt/gantt-studio/app
RUN chmod +x /opt/gantt-studio/app/gan2latex.py \
             /opt/gantt-studio/app/server.py \
             /opt/gantt-studio/app/sync_cli.py \
    && ln -s /opt/gantt-studio/app/gan2latex.py /usr/local/bin/gan2latex \
    && ln -s /opt/gantt-studio/app/sync_cli.py /usr/local/bin/gantt-sync \
    && chmod -R a+rX /opt/gantt-studio

WORKDIR /workspace
EXPOSE 8765

# Sin ENTRYPOINT fijo para mantener compatibilidad directa con LaTeX Workshop (`latexmk`)
CMD ["python3", "/opt/gantt-studio/app/server.py", "--host", "0.0.0.0", "--port", "8765", "--workspace", "/workspace"]
