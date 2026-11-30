#!/usr/bin/env python3
"""Servidor web multi-diagrama para Gantt Studio (solo biblioteca estándar de Python 3.10+).

Soporta:
  - Múltiples cronogramas *.gan en --workspace
  - Autoguardado y copias rotativas (.gantt-backups/)
  - Endpoints GET/PUT /api/projects/<slug>/gan con ETag (If-Match) para pull/push seguro
  - Compilación nativa de PDF vía latexmk (sin docker.sock) usando plantilla del proyecto o por defecto
  - Exportación estándar a Microsoft Project XML (MSPDI)
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

APP_DIR = Path(__file__).resolve().parent
UI_DIR = APP_DIR / "ui"
DEFAULT_TEX_TEMPLATE = APP_DIR / "templates" / "default_report.tex"

if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from gan2latex import (  # noqa: E402
    DEFAULT_GROUP_PALETTE,
    convert_gan_to_latex,
    lighten_hex_color,
    normalize_hex_color,
    parse_gan_file,
)

SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
MAX_BACKUPS_PER_SLUG = 30


def sanitize_slug(raw: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw.strip().lower()).strip("_-")
    if not slug or not SLUG_RE.match(slug):
        raise ValueError("Nombre de archivo inválido. Usa solo letras, números, guiones o guion bajo.")
    return slug


def file_etag(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def create_backup(gan_path: Path, workspace: Path) -> None:
    if not gan_path.exists():
        return
    bdir = workspace / ".gantt-backups"
    bdir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest = bdir / f"{gan_path.stem}_{ts}.gan"
    shutil.copy2(gan_path, dest)

    existing = sorted(bdir.glob(f"{gan_path.stem}_*.gan"))
    if len(existing) > MAX_BACKUPS_PER_SLUG:
        for old in existing[:-MAX_BACKUPS_PER_SLUG]:
            old.unlink(missing_ok=True)


def list_projects(workspace: Path) -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    for gan_path in sorted(workspace.glob("*.gan")):
        slug = gan_path.stem
        try:
            tree = ET.parse(gan_path)
            name = tree.getroot().attrib.get("name", slug)
        except Exception:
            name = slug
        stat = gan_path.stat()
        projects.append(
            {
                "slug": slug,
                "filename": gan_path.name,
                "name": name,
                "etag": file_etag(gan_path),
                "updatedAt": int(stat.st_mtime),
            }
        )
    return projects


def create_starter_gan(gan_path: Path, title: str, start_iso: str | None = None) -> None:
    start = start_iso or dt.date.today().isoformat()
    d1 = dt.date.fromisoformat(start)
    model = {
        "name": title,
        "company": "Equipo de Proyecto",
        "projectStart": start,
        "resources": [
            {"id": "0", "name": "Coordinación"},
            {"id": "1", "name": "Desarrollo"},
            {"id": "2", "name": "Revisión / QA"},
        ],
        "tasks": [
            {
                "id": "1",
                "parentId": None,
                "name": "Fase 1: Planificación y Diseño",
                "start": d1.isoformat(),
                "duration": 7,
                "isMilestone": False,
                "isGroup": True,
                "color": DEFAULT_GROUP_PALETTE[0],
                "resourceIds": [],
            },
            {
                "id": "11",
                "parentId": "1",
                "name": "Levantamiento de requerimientos",
                "start": d1.isoformat(),
                "duration": 3,
                "isMilestone": False,
                "isGroup": False,
                "color": lighten_hex_color(DEFAULT_GROUP_PALETTE[0], 0.22),
                "resourceIds": ["0"],
            },
            {
                "id": "12",
                "parentId": "1",
                "name": "Diseño técnico y validación",
                "start": (d1 + dt.timedelta(days=3)).isoformat(),
                "duration": 4,
                "isMilestone": False,
                "isGroup": False,
                "color": lighten_hex_color(DEFAULT_GROUP_PALETTE[0], 0.22),
                "resourceIds": ["1"],
            },
            {
                "id": "13",
                "parentId": "1",
                "name": "Hito 1: Aprobación de diseño",
                "start": (d1 + dt.timedelta(days=7)).isoformat(),
                "duration": 0,
                "isMilestone": True,
                "isGroup": False,
                "color": "#B91C1C",
                "resourceIds": ["0"],
            },
            {
                "id": "2",
                "parentId": None,
                "name": "Fase 2: Implementación y Cierre",
                "start": (d1 + dt.timedelta(days=7)).isoformat(),
                "duration": 14,
                "isMilestone": False,
                "isGroup": True,
                "color": DEFAULT_GROUP_PALETTE[1],
                "resourceIds": [],
            },
            {
                "id": "21",
                "parentId": "2",
                "name": "Desarrollo principal",
                "start": (d1 + dt.timedelta(days=7)).isoformat(),
                "duration": 9,
                "isMilestone": False,
                "isGroup": False,
                "color": lighten_hex_color(DEFAULT_GROUP_PALETTE[1], 0.22),
                "resourceIds": ["1"],
            },
            {
                "id": "22",
                "parentId": "2",
                "name": "Pruebas integrales y entrega",
                "start": (d1 + dt.timedelta(days=16)).isoformat(),
                "duration": 5,
                "isMilestone": False,
                "isGroup": False,
                "color": lighten_hex_color(DEFAULT_GROUP_PALETTE[1], 0.22),
                "resourceIds": ["2"],
            },
            {
                "id": "23",
                "parentId": "2",
                "name": "Hito 2: Cierre del proyecto",
                "start": (d1 + dt.timedelta(days=21)).isoformat(),
                "duration": 0,
                "isMilestone": True,
                "isGroup": False,
                "color": "#B91C1C",
                "resourceIds": ["0"],
            },
        ],
        "dependencies": [
            {"from": "11", "to": "12", "type": "2"},
            {"from": "12", "to": "13", "type": "2"},
            {"from": "13", "to": "21", "type": "2"},
            {"from": "21", "to": "22", "type": "2"},
            {"from": "22", "to": "23", "type": "2"},
        ],
    }
    save_json_model_to_gan(model, gan_path)


def gan_to_json_model(gan_path: Path) -> dict[str, Any]:
    """Convierte un archivo .gan a un modelo JSON limpio para el editor web."""
    schedule = parse_gan_file(gan_path)
    tree = ET.parse(gan_path)
    root = tree.getroot()

    parent_map: dict[str, str | None] = {}
    tasks_node = root.find("./tasks")
    if tasks_node is not None:
        def map_parents(elem: ET.Element, parent_id: str | None) -> None:
            for child in elem:
                if child.tag == "task":
                    cid = child.attrib["id"]
                    parent_map[cid] = parent_id
                    map_parents(child, cid)
        map_parents(tasks_node, None)

    resources: list[dict[str, str]] = []
    for res in root.findall("./resources/resource"):
        resources.append(
            {
                "id": res.attrib.get("id", ""),
                "name": res.attrib.get("name", "").strip(),
            }
        )

    predecessors_map: dict[str, list[dict[str, str]]] = {}
    for dep in schedule.dependencies:
        predecessors_map.setdefault(dep.target_id, []).append(
            {"from": dep.source_id, "type": dep.dep_type}
        )

    res_name_to_id = {r["name"]: r["id"] for r in resources}

    tasks_json: list[dict[str, Any]] = []
    for t in schedule.tasks:
        tasks_json.append(
            {
                "id": t.task_id,
                "parentId": parent_map.get(t.task_id),
                "wbs": t.wbs,
                "name": t.name,
                "start": t.start.isoformat(),
                "endExclusive": t.end_exclusive.isoformat(),
                "duration": t.duration_days,
                "isMilestone": t.is_milestone,
                "isGroup": t.is_group,
                "depth": t.depth,
                "topGroupIndex": t.top_group_index,
                "color": t.color,
                "resources": t.resources,
                "resourceIds": [res_name_to_id[r] for r in t.resources if r in res_name_to_id],
                "predecessors": predecessors_map.get(t.task_id, []),
            }
        )

    return {
        "slug": gan_path.stem,
        "filename": gan_path.name,
        "etag": file_etag(gan_path),
        "name": schedule.name,
        "company": schedule.company,
        "projectStart": schedule.project_start.isoformat(),
        "projectEndExclusive": schedule.project_end_exclusive.isoformat(),
        "totalDays": schedule.total_days,
        "totalWeeks": schedule.total_weeks,
        "resources": resources,
        "tasks": tasks_json,
        "dependencies": [
            {"from": d.source_id, "to": d.target_id, "type": d.dep_type}
            for d in schedule.dependencies
        ],
    }


def save_json_model_to_gan(model: dict[str, Any], gan_path: Path) -> None:
    """Serializa el modelo JSON del editor de vuelta a un archivo .gan XML válido."""
    tasks_list: list[dict[str, Any]] = model.get("tasks", [])
    resources_list: list[dict[str, Any]] = model.get("resources", [])
    deps_list: list[dict[str, Any]] = model.get("dependencies", [])

    deps_by_source: dict[str, list[dict[str, Any]]] = {}
    for d in deps_list:
        src = str(d.get("from", ""))
        tgt = str(d.get("to", ""))
        if src and tgt and src != tgt:
            deps_by_source.setdefault(src, []).append({"to": tgt, "type": str(d.get("type", "2"))})

    children_by_parent: dict[str | None, list[dict[str, Any]]] = {}
    for t in tasks_list:
        pid = t.get("parentId")
        pid_key = str(pid) if pid not in (None, "") else None
        children_by_parent.setdefault(pid_key, []).append(t)

    project_start = model.get("projectStart") or dt.date.today().isoformat()
    try:
        view_date = (dt.date.fromisoformat(project_start) - dt.timedelta(days=4)).isoformat()
    except ValueError:
        view_date = dt.date.today().isoformat()

    root = ET.Element(
        "project",
        {
            "name": str(model.get("name", gan_path.stem)),
            "company": str(model.get("company", "")),
            "webLink": "",
            "view-date": view_date,
            "view-index": "0",
            "gantt-divider-location": "460",
            "resource-divider-location": "300",
            "version": "3.3.3300",
            "locale": "es_PE",
        },
    )

    desc = ET.SubElement(root, "description")
    desc.text = str(model.get("description", "Cronograma gestionado con Gantt Studio."))

    view = ET.SubElement(root, "view", {"zooming-state": "default:4", "id": "gantt-chart"})
    for fid, fname, width, order in [
        ("tpd3", "Nombre", "270", "0"),
        ("tpd4", "Fecha de inicio", "70", "1"),
        ("tpd5", "Fecha de fin", "70", "2"),
        ("tpd6", "Duración", "50", "3"),
    ]:
        ET.SubElement(view, "field", {"id": fid, "name": fname, "width": width, "order": order})

    calendars = ET.SubElement(root, "calendars")
    day_types = ET.SubElement(calendars, "day-types")
    ET.SubElement(day_types, "day-type", {"id": "0"})
    ET.SubElement(day_types, "day-type", {"id": "1"})
    ET.SubElement(
        day_types,
        "default-week",
        {
            "id": "1",
            "name": "Calendario continuo",
            "sun": "0",
            "mon": "0",
            "tue": "0",
            "wed": "0",
            "thu": "0",
            "fri": "0",
            "sat": "0",
        },
    )
    ET.SubElement(day_types, "only-show-weekends", {"value": "false"})
    ET.SubElement(day_types, "overriden-day-types")
    ET.SubElement(day_types, "days")

    tasks_elem = ET.SubElement(root, "tasks", {"empty-milestones": "true"})
    tprops = ET.SubElement(tasks_elem, "taskproperties")
    for pid, pname, vtype in [
        ("tpd0", "type", "icon"),
        ("tpd1", "priority", "icon"),
        ("tpd2", "info", "icon"),
        ("tpd3", "name", "text"),
        ("tpd4", "begindate", "date"),
        ("tpd5", "enddate", "date"),
        ("tpd6", "duration", "int"),
        ("tpd7", "completion", "int"),
        ("tpd8", "coordinator", "text"),
        ("tpd9", "predecessorsr", "text"),
    ]:
        ET.SubElement(tprops, "taskproperty", {"id": pid, "name": pname, "type": "default", "valuetype": vtype})

    def append_tasks(parent_elem: ET.Element, parent_id: str | None) -> None:
        for t in children_by_parent.get(parent_id, []):
            tid = str(t["id"])
            is_milestone = bool(t.get("isMilestone", False))
            duration = 0 if is_milestone else max(1, int(t.get("duration", 1)))
            color = normalize_hex_color(t.get("color"), "#1F6AA5").lower()
            attrs = {
                "id": tid,
                "name": str(t.get("name", f"Actividad {tid}")).strip(),
                "color": color,
                "meeting": "true" if is_milestone else "false",
                "start": str(t.get("start", project_start)),
                "duration": str(duration),
                "complete": "0",
                "expand": "true",
            }
            t_elem = ET.SubElement(parent_elem, "task", attrs)
            for dep in deps_by_source.get(tid, []):
                ET.SubElement(
                    t_elem,
                    "depend",
                    {
                        "id": str(dep["to"]),
                        "type": str(dep.get("type", "2")),
                        "difference": "0",
                        "hardness": "Strong",
                    },
                )
            append_tasks(t_elem, tid)

    append_tasks(tasks_elem, None)

    res_elem = ET.SubElement(root, "resources")
    res_name_to_id: dict[str, str] = {}
    for idx, res in enumerate(resources_list):
        rid = str(res.get("id", idx))
        rname = str(res.get("name", f"Rol {idx}")).strip()
        res_name_to_id[rname] = rid
        ET.SubElement(
            res_elem,
            "resource",
            {
                "id": rid,
                "name": rname,
                "function": "Default:1" if idx == 0 else "Default:0",
                "contacts": "",
                "phone": "",
            },
        )

    allocs_elem = ET.SubElement(root, "allocations")
    for t in tasks_list:
        if t.get("isGroup"):
            continue
        tid = str(t["id"])
        rids: list[str] = []
        if t.get("resourceIds"):
            rids = [str(r) for r in t["resourceIds"]]
        elif t.get("resources"):
            rids = [res_name_to_id[r] for r in t["resources"] if r in res_name_to_id]
        for pos, rid in enumerate(rids):
            ET.SubElement(
                allocs_elem,
                "allocation",
                {
                    "task-id": tid,
                    "resource-id": rid,
                    "function": "Default:1" if rid == "0" else "Default:0",
                    "responsible": "true" if pos == 0 else "false",
                    "load": "100.0",
                },
            )

    ET.SubElement(root, "vacations")
    ET.SubElement(root, "previous")
    ET.SubElement(root, "roles", {"roleset-name": "Default"})

    ET.indent(root, space="    ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    gan_path.write_bytes(xml_bytes + b"\n")


def export_mspdi_xml(gan_path: Path) -> bytes:
    """Genera un archivo XML estándar de Microsoft Project (MSPDI)."""
    schedule = parse_gan_file(gan_path)
    ns = "http://schemas.microsoft.com/project"
    ET.register_namespace("", ns)

    def tag(name: str) -> str:
        return f"{{{ns}}}{name}"

    proj = ET.Element(tag("Project"))
    ET.SubElement(proj, tag("SaveVersion")).text = "14"
    ET.SubElement(proj, tag("Name")).text = schedule.name
    ET.SubElement(proj, tag("Title")).text = schedule.name
    ET.SubElement(proj, tag("Company")).text = schedule.company or "Equipo"
    ET.SubElement(proj, tag("ScheduleFromStart")).text = "1"
    ET.SubElement(proj, tag("StartDate")).text = f"{schedule.project_start.isoformat()}T08:00:00"
    end_inc = schedule.project_end_exclusive - dt.timedelta(days=1)
    ET.SubElement(proj, tag("FinishDate")).text = f"{end_inc.isoformat()}T17:00:00"
    ET.SubElement(proj, tag("CalendarUID")).text = "1"
    ET.SubElement(proj, tag("MinutesPerDay")).text = "480"
    ET.SubElement(proj, tag("MinutesPerWeek")).text = "3360"
    ET.SubElement(proj, tag("DaysPerMonth")).text = "30"

    cals = ET.SubElement(proj, tag("Calendars"))
    cal = ET.SubElement(cals, tag("Calendar"))
    ET.SubElement(cal, tag("UID")).text = "1"
    ET.SubElement(cal, tag("Name")).text = "Calendario continuo"
    ET.SubElement(cal, tag("IsBaseCalendar")).text = "1"
    wdays = ET.SubElement(cal, tag("WeekDays"))
    for day_type in range(1, 8):
        wd = ET.SubElement(wdays, tag("WeekDay"))
        ET.SubElement(wd, tag("DayType")).text = str(day_type)
        ET.SubElement(wd, tag("DayWorking")).text = "1"
        wtimes = ET.SubElement(wd, tag("WorkingTimes"))
        wt = ET.SubElement(wtimes, tag("WorkingTime"))
        ET.SubElement(wt, tag("FromTime")).text = "08:00:00"
        ET.SubElement(wt, tag("ToTime")).text = "17:00:00"

    uid_map = {t.task_id: idx for idx, t in enumerate(schedule.tasks, start=1)}
    preds_by_target: dict[str, list[tuple[str, str]]] = {}
    for dep in schedule.dependencies:
        preds_by_target.setdefault(dep.target_id, []).append((dep.source_id, dep.dep_type))

    mspdi_dep_map = {"3": "0", "2": "1", "4": "2", "1": "3"}

    tasks_el = ET.SubElement(proj, tag("Tasks"))
    t0 = ET.SubElement(tasks_el, tag("Task"))
    ET.SubElement(t0, tag("UID")).text = "0"
    ET.SubElement(t0, tag("ID")).text = "0"
    ET.SubElement(t0, tag("Name")).text = schedule.name
    ET.SubElement(t0, tag("OutlineLevel")).text = "0"
    ET.SubElement(t0, tag("Summary")).text = "1"

    for t in schedule.tasks:
        uid = uid_map[t.task_id]
        tel = ET.SubElement(tasks_el, tag("Task"))
        ET.SubElement(tel, tag("UID")).text = str(uid)
        ET.SubElement(tel, tag("ID")).text = str(uid)
        ET.SubElement(tel, tag("Name")).text = t.name
        ET.SubElement(tel, tag("WBS")).text = t.wbs
        ET.SubElement(tel, tag("OutlineNumber")).text = t.wbs
        ET.SubElement(tel, tag("OutlineLevel")).text = str(t.depth + 1)
        ET.SubElement(tel, tag("Summary")).text = "1" if t.is_group else "0"
        ET.SubElement(tel, tag("Milestone")).text = "1" if t.is_milestone else "0"
        ET.SubElement(tel, tag("Manual")).text = "0"
        ET.SubElement(tel, tag("Start")).text = f"{t.start.isoformat()}T08:00:00"
        finish_date = t.start if t.is_milestone else max(t.start, t.end_exclusive - dt.timedelta(days=1))
        ET.SubElement(tel, tag("Finish")).text = f"{finish_date.isoformat()}T17:00:00"
        hours = 0 if t.is_milestone else t.duration_days * 8
        ET.SubElement(tel, tag("Duration")).text = f"PT{hours}H0M0S"
        ET.SubElement(tel, tag("DurationFormat")).text = "7"

        for src_id, dep_type in preds_by_target.get(t.task_id, []):
            if src_id in uid_map:
                plink = ET.SubElement(tel, tag("PredecessorLink"))
                ET.SubElement(plink, tag("PredecessorUID")).text = str(uid_map[src_id])
                ET.SubElement(plink, tag("Type")).text = mspdi_dep_map.get(dep_type, "1")

    res_names: list[str] = []
    for t in schedule.tasks:
        for r in t.resources:
            if r not in res_names:
                res_names.append(r)

    res_el = ET.SubElement(proj, tag("Resources"))
    res_uid_map: dict[str, int] = {}
    for idx, rname in enumerate(res_names, start=1):
        res_uid_map[rname] = idx
        rel = ET.SubElement(res_el, tag("Resource"))
        ET.SubElement(rel, tag("UID")).text = str(idx)
        ET.SubElement(rel, tag("ID")).text = str(idx)
        ET.SubElement(rel, tag("Name")).text = rname
        ET.SubElement(rel, tag("Type")).text = "1"

    assign_el = ET.SubElement(proj, tag("Assignments"))
    assign_uid = 1
    for t in schedule.tasks:
        if t.is_group:
            continue
        for rname in t.resources:
            ael = ET.SubElement(assign_el, tag("Assignment"))
            ET.SubElement(ael, tag("UID")).text = str(assign_uid)
            ET.SubElement(ael, tag("TaskUID")).text = str(uid_map[t.task_id])
            ET.SubElement(ael, tag("ResourceUID")).text = str(res_uid_map[rname])
            assign_uid += 1

    ET.indent(proj, space="  ")
    return ET.tostring(proj, encoding="utf-8", xml_declaration=True) + b"\n"


def compile_project_pdf(workspace: Path, slug: str) -> tuple[bool, Path | None, str]:
    """Genera los .tex de `<slug>.gan` y compila `build/<slug>.pdf` usando latexmk nativo."""
    gan_path = workspace / f"{slug}.gan"
    build_dir = workspace / "build"
    convert_gan_to_latex(gan_path, build_dir, prefix=slug)

    # Prioridad: <slug>.tex en el workspace -> plantilla genérica integrada
    custom_tex = workspace / f"{slug}.tex"
    if custom_tex.is_file():
        tex_to_compile = custom_tex
    else:
        rendered_tex = build_dir / f"{slug}_report.tex"
        tpl = DEFAULT_TEX_TEMPLATE.read_text(encoding="utf-8").replace("__SLUG__", slug)
        rendered_tex.write_text(tpl, encoding="utf-8")
        tex_to_compile = rendered_tex

    cmd = [
        "latexmk",
        "-pdf",
        "-interaction=nonstopmode",
        "-file-line-error",
        f"-jobname={slug}",
        f"-outdir={build_dir}",
        str(tex_to_compile),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(workspace),
        capture_output=True,
        text=True,
        timeout=90,
    )
    pdf_path = build_dir / f"{slug}.pdf"
    if proc.returncode != 0 or not pdf_path.exists():
        tail = "\n".join((proc.stdout + "\n" + proc.stderr).splitlines()[-25:])
        return False, None, tail
    return True, pdf_path, ""


class GanttStudioHandler(BaseHTTPRequestHandler):
    workspace: Path = Path("/workspace")

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"[gantt-studio] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK, etag: str | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if etag:
            self.send_header("ETag", f'"{etag}"')
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        filename: str | None = None,
        etag: str | None = None,
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if etag:
            self.send_header("ETag", f'"{etag}"')
        self.end_headers()
        self.wfile.write(data)

    def _resolve_gan(self, raw_slug: str) -> tuple[str, Path] | None:
        try:
            slug = sanitize_slug(unquote(raw_slug))
        except ValueError:
            self._send_json({"error": "Slug inválido"}, status=HTTPStatus.BAD_REQUEST)
            return None
        gan_path = self.workspace / f"{slug}.gan"
        if not gan_path.is_file():
            self._send_json({"error": f"No existe el cronograma '{slug}.gan'"}, status=HTTPStatus.NOT_FOUND)
            return None
        return slug, gan_path

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json({"ok": True, "workspace": str(self.workspace)})
            return

        if path == "/api/projects":
            self._send_json({"projects": list_projects(self.workspace)})
            return

        m = re.match(r"^/api/projects/([^/]+)(?:/(gan|pdf|mspdi))?$", path)
        if m:
            resolved = self._resolve_gan(m.group(1))
            if not resolved:
                return
            slug, gan_path = resolved
            action = m.group(2)

            if action is None:
                try:
                    model = gan_to_json_model(gan_path)
                    self._send_json(model, etag=model["etag"])
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if action == "gan":
                dl = f"{slug}.gan" if qs.get("download") == ["1"] else None
                self._send_bytes(gan_path.read_bytes(), "application/xml; charset=utf-8", filename=dl, etag=file_etag(gan_path))
                return

            if action == "mspdi":
                try:
                    xml_bytes = export_mspdi_xml(gan_path)
                    self._send_bytes(xml_bytes, "application/xml; charset=utf-8", filename=f"{slug}_msproject.xml")
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if action == "pdf":
                pdf_path = self.workspace / "build" / f"{slug}.pdf"
                if not pdf_path.is_file():
                    self._send_json({"error": "PDF aún no compilado. Pulsa 'Compilar PDF' primero."}, status=HTTPStatus.NOT_FOUND)
                    return
                dl = f"{slug}.pdf" if qs.get("download") == ["1"] else None
                self._send_bytes(pdf_path.read_bytes(), "application/pdf", filename=dl)
                return

        # Archivos estáticos de la UI
        rel_path = "index.html" if path in ("/", "") else path.lstrip("/")
        file_path = (UI_DIR / rel_path).resolve()
        if not str(file_path).startswith(str(UI_DIR.resolve())) or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Recurso no encontrado")
            return

        mime, _ = mimetypes.guess_type(str(file_path))
        self._send_bytes(file_path.read_bytes(), mime or "application/octet-stream")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/projects":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                title = str(payload.get("name", "Nuevo Cronograma")).strip() or "Nuevo Cronograma"
                raw_slug = str(payload.get("slug") or title)
                slug = sanitize_slug(raw_slug)
                gan_path = self.workspace / f"{slug}.gan"
                if gan_path.exists():
                    self._send_json({"ok": False, "error": f"Ya existe '{slug}.gan'"}, status=HTTPStatus.CONFLICT)
                    return
                create_starter_gan(gan_path, title, payload.get("projectStart"))
                convert_gan_to_latex(gan_path, self.workspace / "build", prefix=slug)
                model = gan_to_json_model(gan_path)
                self._send_json({"ok": True, "project": model}, status=HTTPStatus.CREATED, etag=model["etag"])
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        m = re.match(r"^/api/projects/([^/]+)(?:/(compile-pdf))?$", path)
        if m:
            resolved = self._resolve_gan(m.group(1))
            if not resolved:
                return
            slug, gan_path = resolved
            action = m.group(2)

            if action is None:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    model = json.loads(self.rfile.read(length).decode("utf-8"))
                    create_backup(gan_path, self.workspace)
                    save_json_model_to_gan(model, gan_path)
                    convert_gan_to_latex(gan_path, self.workspace / "build", prefix=slug)
                    refreshed = gan_to_json_model(gan_path)
                    self._send_json({"ok": True, "schedule": refreshed}, etag=refreshed["etag"])
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if action == "compile-pdf":
                try:
                    ok, pdf_path, log_tail = compile_project_pdf(self.workspace, slug)
                    if not ok or pdf_path is None:
                        self._send_json(
                            {"ok": False, "error": "Error al compilar LaTeX", "log": log_tail},
                            status=HTTPStatus.INTERNAL_SERVER_ERROR,
                        )
                        return
                    self._send_json(
                        {
                            "ok": True,
                            "pdfUrl": f"/api/projects/{slug}/pdf?t={int(time.time() * 1000)}",
                            "pdfPath": f"build/{slug}.pdf",
                            "sizeBytes": pdf_path.stat().st_size,
                        }
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

        self.send_error(HTTPStatus.NOT_FOUND, "Endpoint no encontrado")

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        m = re.match(r"^/api/projects/([^/]+)/gan$", parsed.path)
        if not m:
            self.send_error(HTTPStatus.NOT_FOUND, "Endpoint no encontrado")
            return

        try:
            slug = sanitize_slug(unquote(m.group(1)))
        except ValueError as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        gan_path = self.workspace / f"{slug}.gan"
        if_match = (self.headers.get("If-Match") or "").strip().strip('"')
        if gan_path.exists() and if_match and if_match != "*" and if_match != file_etag(gan_path):
            self._send_json(
                {
                    "ok": False,
                    "error": "Conflicto de versión: el cronograma remoto cambió. Ejecuta `pull` primero o usa `--force`.",
                    "remoteEtag": file_etag(gan_path),
                },
                status=HTTPStatus.CONFLICT,
            )
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_xml = self.rfile.read(length)
            # Validar que es XML válido antes de sobrescribir
            ET.fromstring(raw_xml)
            create_backup(gan_path, self.workspace)
            gan_path.write_bytes(raw_xml)
            convert_gan_to_latex(gan_path, self.workspace / "build", prefix=slug)
            new_etag = file_etag(gan_path)
            self._send_json({"ok": True, "slug": slug, "etag": new_etag}, etag=new_etag)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def main() -> None:
    parser = argparse.ArgumentParser(description="Servidor web multi-diagrama Gantt Studio")
    parser.add_argument("--host", default="0.0.0.0", help="Host de escucha (por defecto: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="Puerto HTTP (por defecto: 8765)")
    parser.add_argument("--workspace", type=Path, default=Path("/workspace"), help="Directorio con archivos *.gan")
    args = parser.parse_args()

    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    GanttStudioHandler.workspace = workspace

    server = ThreadingHTTPServer((args.host, args.port), GanttStudioHandler)
    print(f"[gantt-studio] Escuchando en http://{args.host}:{args.port}")
    print(f"[gantt-studio] Workspace: {workspace} ({len(list(workspace.glob('*.gan')))} archivos .gan)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[gantt-studio] Servidor detenido.")
        server.server_close()


if __name__ == "__main__":
    main()
