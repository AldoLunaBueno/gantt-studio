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


def test_four_level_deep_hierarchy_rollup_and_latex(tmp_path: Path) -> None:
    from server import export_mspdi_xml, gan_to_json_model, save_json_model_to_gan

    gan_file = tmp_path / "deep.gan"
    model = {
        "name": "Proyecto Multinivel",
        "company": "Equipo",
        "projectStart": "2026-12-01",
        "resources": [{"id": "0", "name": "Arquitecto de Software"}],
        "tasks": [
            {"id": "1", "parentId": None, "name": "Fase MAP", "start": "2026-12-01", "duration": 1, "color": "#0D6E6E"},
            {"id": "11", "parentId": "1", "name": "Actividad A: Ingesta", "start": "2026-12-01", "duration": 1, "color": "#149191"},
            {"id": "111", "parentId": "11", "name": "A.1 Agrupación y validación", "start": "2026-12-01", "duration": 1, "color": "#149191"},
            {"id": "1111", "parentId": "111", "name": "A.1.1 Detección por nomenclatura", "start": "2026-12-01", "duration": 3, "color": "#2BB3B3", "resourceIds": ["0"]},
            {"id": "1112", "parentId": "111", "name": "A.1.2 Espera controlada HITL 1", "start": "2026-12-04", "duration": 4, "color": "#2BB3B3", "resourceIds": ["0"]},
        ],
        "dependencies": [{"from": "1111", "to": "1112", "type": "2"}],
    }
    save_json_model_to_gan(model, gan_file)

    sched = parse_gan_file(gan_file)
    wbs_codes = [t.wbs for t in sched.tasks]
    assert wbs_codes == ["1", "1.1", "1.1.1", "1.1.1.1", "1.1.1.2"]
    assert sched.tasks[0].duration_days == 7
    assert sched.tasks[1].duration_days == 7
    assert sched.tasks[2].duration_days == 7

    reloaded = gan_to_json_model(gan_file)
    assert [t["depth"] for t in reloaded["tasks"]] == [0, 1, 2, 3, 3]

    out = convert_gan_to_latex(gan_file, tmp_path / "build")
    table_tex = out["table"].read_text(encoding="utf-8")
    gantt_tex = out["gantt"].read_text(encoding="utf-8")

    assert r"\rowcolor{ganttSubLight}" in table_tex
    assert r"\hspace{0.75em}" in table_tex
    assert r"\hspace{1.50em}" in table_tex
    assert r"\hspace{2.25em}" in table_tex
    assert r"\ganttgroup[name=t111" in gantt_tex
    assert r"\ganttbar[name=t1111" in gantt_tex

    xml_bytes = export_mspdi_xml(gan_file)
    assert b"<OutlineLevel>4</OutlineLevel>" in xml_bytes
