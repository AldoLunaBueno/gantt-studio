"""Pruebas unitarias para gan2latex.py (genérico, colores y leyenda dinámicos)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "app"))

from gan2latex import convert_gan_to_latex, latex_escape, parse_gan_file  # noqa: E402
from server import create_starter_gan  # noqa: E402


def test_starter_gan_converts_with_dynamic_colors_and_legend(tmp_path: Path) -> None:
    gan_file = tmp_path / "demo_tesis.gan"
    create_starter_gan(gan_file, "Plan de Tesis", "2026-03-01")

    sched = parse_gan_file(gan_file)
    assert sched.name == "Plan de Tesis"
    assert sched.total_days == 21
    assert sched.total_weeks == 3

    out = convert_gan_to_latex(gan_file, tmp_path / "build")
    meta_tex = out["metadata"].read_text(encoding="utf-8")
    table_tex = out["table"].read_text(encoding="utf-8")
    gantt_tex = out["gantt"].read_text(encoding="utf-8")
    legend_tex = out["legend"].read_text(encoding="utf-8")

    assert r"\definecolor{ganttGrp1}{HTML}{003B71}" in gantt_tex
    assert r"\definecolor{ganttGrp2}{HTML}{0D6E6E}" in gantt_tex
    assert r"\setganttlinklabel{f-s}{}" in gantt_tex
    assert r"\gantttitle{S1}{2}" in gantt_tex
    assert r"\gantttitle{S3}{2}" in gantt_tex
    assert "Plan de Tesis" in meta_tex
    assert "Fase 1: Planificación y Diseño" in table_tex
    assert "Fase 2: Implementación y Cierre" in legend_tex


def test_latex_escape_preserves_spanish_accents() -> None:
    escaped = latex_escape("Evaluación 100% & diseño_base #2 ($99)")
    assert r"\%" in escaped and r"\&" in escaped and r"\_" in escaped and r"\#" in escaped and r"\$" in escaped
    assert "Evaluación" in escaped and "diseño" in escaped
