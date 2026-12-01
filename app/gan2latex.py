#!/usr/bin/env python3
"""Conversor genérico de GanttProject (.gan XML) a fragmentos LaTeX en escala semanal.

Genera 4 archivos autocontenidos en `out_dir` con el prefijo `<slug>`:
  1. <slug>_meta.tex    -> Macros de metadatos y definiciones de color dinámicas
  2. <slug>_table.tex   -> Tabla EDT/WBS (longtable + booktabs) por semanas
  3. <slug>_gantt.tex   -> Diagrama vectorial pgfgantt en escala semanal (S1..SN)
  4. <slug>_legend.tex  -> Leyenda dinámica generada a partir de los bloques raíz
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SPANISH_MONTHS = {
    1: "Ene",
    2: "Feb",
    3: "Mar",
    4: "Abr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dic",
}

DEFAULT_GROUP_PALETTE = [
    "#003B71",
    "#0D6E6E",
    "#2B4C7E",
    "#5B4B8A",
    "#9A3412",
    "#1E6B52",
    "#6D28D9",
    "#334155",
]

GP_WEEKDAY_ATTRS = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}

GP_DEPEND_TYPES = {
    "1": "s-s",
    "2": "f-s",
    "3": "f-f",
    "4": "s-f",
}

HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")

LATEX_SPECIAL_CHARS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
LATEX_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in LATEX_SPECIAL_CHARS))


@dataclass
class Dependency:
    source_id: str
    target_id: str
    dep_type: str = "2"


@dataclass
class Task:
    task_id: str
    wbs: str
    name: str
    start: dt.date
    end_exclusive: dt.date
    duration_days: int
    is_milestone: bool
    is_group: bool
    depth: int
    top_group_index: int
    color: str
    resources: list[str] = field(default_factory=list)
    children: list["Task"] = field(default_factory=list)


@dataclass
class ProjectSchedule:
    name: str
    company: str
    project_start: dt.date
    project_end_exclusive: dt.date
    total_days: int
    total_weeks: int
    tasks: list[Task]
    dependencies: list[Dependency]


def latex_escape(text: str) -> str:
    """Escapa caracteres especiales de LaTeX preservando UTF-8 en español."""
    return LATEX_ESCAPE_RE.sub(lambda m: LATEX_SPECIAL_CHARS[m.group(0)], text)


def normalize_hex_color(raw: str | None, fallback: str = "#1F6AA5") -> str:
    """Normaliza un color a formato '#RRGGBB' en mayúsculas."""
    if raw:
        m = HEX_COLOR_RE.match(raw.strip())
        if m:
            return f"#{m.group(1).upper()}"
    return fallback.upper()


def lighten_hex_color(hex_color: str, factor: float = 0.24) -> str:
    """Aclara un color '#RRGGBB' mezclándolo con blanco para diferenciar barra vs grupo."""
    clean = normalize_hex_color(hex_color).lstrip("#")
    r, g, b = int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)
    r = min(255, int(round(r + (255 - r) * factor)))
    g = min(255, int(round(g + (255 - g) * factor)))
    b = min(255, int(round(b + (255 - b) * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


def parse_non_working_weekdays(root: ET.Element) -> set[int]:
    non_working: set[int] = set()
    default_week = root.find(".//calendars//default-week")
    if default_week is None:
        return non_working
    for attr, py_weekday in GP_WEEKDAY_ATTRS.items():
        if default_week.attrib.get(attr, "0") == "1":
            non_working.add(py_weekday)
    return non_working


def add_working_days(start: dt.date, duration: int, non_working: set[int]) -> dt.date:
    if duration <= 0:
        return start
    if not non_working or len(non_working) >= 7:
        return start + dt.timedelta(days=duration)

    current = start
    counted = 0
    while counted < duration:
        if current.weekday() not in non_working:
            counted += 1
        current += dt.timedelta(days=1)
    return current


def parse_gan_file(gan_path: Path) -> ProjectSchedule:
    """Parsea un archivo XML de GanttProject (.gan) en una estructura normalizada."""
    tree = ET.parse(gan_path)
    root = tree.getroot()

    project_name = root.attrib.get("name", gan_path.stem)
    company = root.attrib.get("company", "")
    non_working = parse_non_working_weekdays(root)

    resource_map: dict[str, str] = {}
    for res in root.findall("./resources/resource"):
        res_id = res.attrib.get("id", "")
        res_name = res.attrib.get("name", "").strip()
        if res_id and res_name:
            resource_map[res_id] = res_name

    alloc_map: dict[str, list[tuple[bool, str]]] = {}
    for alloc in root.findall("./allocations/allocation"):
        tid = alloc.attrib.get("task-id", "")
        rid = alloc.attrib.get("resource-id", "")
        responsible = alloc.attrib.get("responsible", "false").lower() == "true"
        if tid and rid in resource_map:
            alloc_map.setdefault(tid, []).append((responsible, resource_map[rid]))

    ordered_resources: dict[str, list[str]] = {}
    for tid, entries in alloc_map.items():
        entries.sort(key=lambda item: (not item[0], item[1]))
        seen: list[str] = []
        for _, rname in entries:
            if rname not in seen:
                seen.append(rname)
        ordered_resources[tid] = seen

    flat_tasks: list[Task] = []
    dependencies: list[Dependency] = []

    def walk_task(elem: ET.Element, wbs_prefix: str, depth: int, top_idx: int, fallback_color: str) -> Task:
        tid = elem.attrib["id"]
        name = elem.attrib.get("name", f"Tarea {tid}").strip()
        start = dt.date.fromisoformat(elem.attrib["start"])
        duration = int(elem.attrib.get("duration", "0"))
        is_milestone = elem.attrib.get("meeting", "false").lower() == "true" or duration == 0
        color = normalize_hex_color(elem.attrib.get("color"), fallback=fallback_color)

        child_elems = [c for c in elem if c.tag == "task"]
        is_group = len(child_elems) > 0

        for dep in elem.findall("./depend"):
            target_id = dep.attrib.get("id", "")
            dep_type = dep.attrib.get("type", "2")
            if target_id:
                dependencies.append(Dependency(source_id=tid, target_id=target_id, dep_type=dep_type))

        end_exclusive = start if is_milestone else add_working_days(start, duration, non_working)

        task = Task(
            task_id=tid,
            wbs=wbs_prefix,
            name=name,
            start=start,
            end_exclusive=end_exclusive,
            duration_days=0 if is_milestone else duration,
            is_milestone=is_milestone and not is_group,
            is_group=is_group,
            depth=depth,
            top_group_index=top_idx,
            color=color,
            resources=ordered_resources.get(tid, []),
        )
        flat_tasks.append(task)

        if is_group:
            child_fallback = lighten_hex_color(color, 0.22)
            children: list[Task] = []
            for idx, child_elem in enumerate(child_elems, start=1):
                child_wbs = f"{wbs_prefix}.{idx}"
                children.append(walk_task(child_elem, child_wbs, depth + 1, top_idx, child_fallback))
            task.children = children
            min_start = min(c.start for c in children)
            max_end = max(c.end_exclusive for c in children)
            task.start = min_start
            task.end_exclusive = max_end
            task.duration_days = max(0, (max_end - min_start).days)

        return task

    tasks_container = root.find("./tasks")
    if tasks_container is None:
        raise ValueError(f"No se encontró el nodo <tasks> en {gan_path}")

    top_task_elems = [c for c in tasks_container if c.tag == "task"]
    for idx, top_elem in enumerate(top_task_elems, start=1):
        palette_color = DEFAULT_GROUP_PALETTE[(idx - 1) % len(DEFAULT_GROUP_PALETTE)]
        walk_task(top_elem, str(idx), depth=0, top_idx=idx, fallback_color=palette_color)

    if not flat_tasks:
        raise ValueError(f"El archivo {gan_path} no contiene tareas.")

    project_start = min(t.start for t in flat_tasks)
    project_end_exclusive = max(t.end_exclusive for t in flat_tasks)
    total_days = max(1, (project_end_exclusive - project_start).days)
    total_weeks = max(1, math.ceil(total_days / 7.0))

    valid_ids = {t.task_id for t in flat_tasks}
    valid_deps = [d for d in dependencies if d.source_id in valid_ids and d.target_id in valid_ids]

    return ProjectSchedule(
        name=project_name,
        company=company,
        project_start=project_start,
        project_end_exclusive=project_end_exclusive,
        total_days=total_days,
        total_weeks=total_weeks,
        tasks=flat_tasks,
        dependencies=valid_deps,
    )


def format_weeks_range(task: Task, project_start: dt.date, total_weeks: int) -> str:
    start_offset = max(0, (task.start - project_start).days)
    if task.is_milestone:
        boundary_day = max(0, start_offset - 1) if start_offset > 0 else 0
        week = min(total_weeks, (boundary_day // 7) + 1)
        return f"S{week}"

    end_inclusive_offset = max(start_offset, (task.end_exclusive - project_start).days - 1)
    w_start = min(total_weeks, (start_offset // 7) + 1)
    w_end = min(total_weeks, (end_inclusive_offset // 7) + 1)
    if w_start == w_end:
        return f"S{w_start}"
    return f"S{w_start}--S{w_end}"


def format_duration_weeks(task: Task) -> str:
    if task.is_milestone:
        return "Hito"
    return f"{task.duration_days} d"


def task_to_halfweek_slots(task: Task, project_start: dt.date, total_slots: int) -> tuple[int, int]:
    start_offset = max(0, (task.start - project_start).days)
    if task.is_milestone:
        slot = int(round((start_offset / 7.0) * 2.0))
        slot = max(1, min(total_slots, slot))
        return slot, slot

    end_offset = max(start_offset + 1, (task.end_exclusive - project_start).days)
    start_slot = int(round((start_offset / 7.0) * 2.0)) + 1
    end_slot = int(round((end_offset / 7.0) * 2.0))

    start_slot = max(1, min(total_slots, start_slot))
    end_slot = max(start_slot, min(total_slots, end_slot))
    return start_slot, end_slot


def compute_month_spans(project_start: dt.date, total_weeks: int) -> list[tuple[str, int]]:
    spans: list[tuple[str, int]] = []
    for week_idx in range(total_weeks):
        midpoint = project_start + dt.timedelta(days=week_idx * 7 + 3)
        label = f"{SPANISH_MONTHS[midpoint.month]} {midpoint.year}"
        if spans and spans[-1][0] == label:
            spans[-1] = (label, spans[-1][1] + 2)
        else:
            spans.append((label, 2))
    return spans


def _collect_group_colors(schedule: ProjectSchedule) -> list[tuple[int, str, str, str]]:
    """Devuelve lista de (top_idx, nombre_corto, hex_group, hex_bar) para cada bloque raíz."""
    root_tasks = [t for t in schedule.tasks if t.depth == 0]
    result: list[tuple[int, str, str, str]] = []
    for idx, rt in enumerate(root_tasks, start=1):
        grp_hex = normalize_hex_color(rt.color, DEFAULT_GROUP_PALETTE[(idx - 1) % len(DEFAULT_GROUP_PALETTE)])
        # Si tiene hijos con color definido distinto del hito, tomar el primero; si no, aclarar el del grupo
        child_bar_color = None
        for ch in rt.children:
            if not ch.is_milestone and ch.color:
                child_bar_color = normalize_hex_color(ch.color)
                break
        bar_hex = child_bar_color or lighten_hex_color(grp_hex, 0.22)
        result.append((idx, rt.name, grp_hex.lstrip("#"), bar_hex.lstrip("#")))
    return result


def _render_color_definitions(schedule: ProjectSchedule) -> list[str]:
    groups = _collect_group_colors(schedule)
    primary_hex = groups[0][2] if groups else "003B71"
    lines = [
        r"\definecolor{ganttAccent}{HTML}{" + primary_hex + "}",
        r"\definecolor{ganttLight}{HTML}{EBF2F8}",
        r"\definecolor{ganttSubLight}{HTML}{F4F8FC}",
        r"\definecolor{ganttHito}{HTML}{B91C1C}",
        r"\definecolor{ganttHitoLight}{HTML}{FDECEC}",
    ]
    for idx, _, grp_hex, bar_hex in groups:
        lines.append(rf"\definecolor{{ganttGrp{idx}}}{{HTML}}{{{grp_hex}}}")
        lines.append(rf"\definecolor{{ganttBar{idx}}}{{HTML}}{{{bar_hex}}}")
    return lines


def render_wbs_table_tex(schedule: ProjectSchedule) -> str:
    """Genera una tabla LaTeX (longtable + booktabs) autocontenida orientada a semanas."""
    lines: list[str] = [
        "% Archivo autogenerado por gan2latex.py — NO editar manualmente.",
        *_render_color_definitions(schedule),
        r"\begingroup",
        r"\small",
        r"\renewcommand{\arraystretch}{1.18}",
        r"\begin{longtable}{@{}l >{\raggedright\arraybackslash}p{7.8cm} c c >{\raggedright\arraybackslash}p{3.3cm}@{}}",
        r"\toprule",
        r"\textbf{EDT} & \textbf{Actividad / Hito} & \textbf{Semanas} & \textbf{Duración} & \textbf{Rol Responsable} \\",
        r"\midrule",
        r"\endfirsthead",
        r"\toprule",
        r"\textbf{EDT} & \textbf{Actividad / Hito} & \textbf{Semanas} & \textbf{Duración} & \textbf{Rol Responsable} \\",
        r"\midrule",
        r"\endhead",
        r"\midrule",
        r"\multicolumn{5}{r}{\footnotesize\textit{Continúa en la página siguiente\ldots}} \\",
        r"\endfoot",
        r"\bottomrule",
        r"\endlastfoot",
    ]

    for task in schedule.tasks:
        wbs_tex = latex_escape(task.wbs)
        name_tex = latex_escape(task.name)
        sem_tex = format_weeks_range(task, schedule.project_start, schedule.total_weeks)
        dur_tex = format_duration_weeks(task)
        roles_tex = latex_escape(", ".join(task.resources)) if task.resources else r"--"

        indent = rf"\hspace{{{task.depth * 0.75:.2f}em}}" if task.depth > 0 else ""

        if task.is_group and task.depth == 0:
            if task.wbs != "1":
                lines.append(r"\addlinespace[4pt]")
            lines.append(
                rf"\rowcolor{{ganttLight}} \textbf{{{wbs_tex}}} & \textbf{{{name_tex}}} & "
                rf"\textbf{{{sem_tex}}} & \textbf{{{dur_tex}}} & \textbf{{{roles_tex}}} \\"
            )
        elif task.is_group:
            lines.append(
                rf"\rowcolor{{ganttSubLight}} \textbf{{{wbs_tex}}} & {indent}\textbf{{{name_tex}}} & "
                rf"\textbf{{{sem_tex}}} & \textbf{{{dur_tex}}} & {roles_tex} \\"
            )
        elif task.is_milestone:
            lines.append(
                rf"\rowcolor{{ganttHitoLight}} \textbf{{{wbs_tex}}} & {indent}\textcolor{{ganttHito}}{{\textbf{{{name_tex}}}}} & "
                rf"\textbf{{{sem_tex}}} & \textcolor{{ganttHito}}{{\textbf{{{dur_tex}}}}} & {roles_tex} \\"
            )
        else:
            lines.append(rf"{wbs_tex} & {indent}{name_tex} & {sem_tex} & {dur_tex} & {roles_tex} \\")

    lines.extend([r"\end{longtable}", r"\endgroup", ""])
    return "\n".join(lines)


def render_pgfgantt_tex(schedule: ProjectSchedule) -> str:
    """Genera el entorno pgfgantt autocontenido en escala semanal limpia (S1..SN)."""
    total_slots = schedule.total_weeks * 2
    month_spans = compute_month_spans(schedule.project_start, schedule.total_weeks)
    if len(schedule.tasks) >= 40:
        y_chart = 0.31
        x_unit = 0.86
    elif len(schedule.tasks) >= 24:
        y_chart = 0.40
        x_unit = 0.76
    else:
        y_chart = 0.48
        x_unit = 0.72

    lines: list[str] = [
        "% Archivo autogenerado por gan2latex.py — NO editar manualmente.",
        *_render_color_definitions(schedule),
        r"\setganttlinklabel{f-s}{}%",
        r"\setganttlinklabel{s-s}{}%",
        r"\setganttlinklabel{f-f}{}%",
        r"\setganttlinklabel{s-f}{}%",
        r"\makeatletter\@ifundefined{ganttChartBox}{\newsavebox{\ganttChartBox}}{}\makeatother",
        r"\sbox{\ganttChartBox}{%",
        r"\begin{ganttchart}[",
        rf"    x unit={x_unit:.2f}cm,",
        r"    y unit title=0.46cm,",
        rf"    y unit chart={y_chart:.2f}cm,",
        r"    vgrid={*{1}{draw=none}, *{1}{dotted, gray!55}},",
        r"    hgrid={*{1}{solid, gray!18}},",
        r"    canvas/.style={draw=gray!50, line width=0.5pt},",
        r"    title/.style={draw=gray!50, fill=ganttAccent!10},",
        r"    title label font=\footnotesize\bfseries\color{ganttAccent},",
        r"    bar/.style={draw=none, rounded corners=1.5pt},",
        r"    bar height=0.68,",
        r"    bar label font=\scriptsize,",
        r"    bar label node/.append style={text width=10.2cm, align=left},",
        r"    group/.append style={fill=ganttAccent, draw=ganttAccent},",
        r"    group top shift=0.28,",
        r"    group height=0.22,",
        r"    group peaks tip position=0,",
        r"    group peaks width=0.35,",
        r"    group peaks height=0.34,",
        r"    group label font=\scriptsize\bfseries\color{ganttAccent},",
        r"    group label node/.append style={text width=10.2cm, align=left},",
        r"    milestone/.style={fill=ganttHito, draw=ganttHito},",
        r"    milestone height=0.58,",
        r"    milestone label font=\scriptsize\bfseries\color{ganttHito},",
        r"    milestone label node/.append style={text width=10.2cm, align=left},",
        r"    link/.style={-latex, draw=gray!65, line width=0.55pt, rounded corners=1.5pt},",
        r"    link bulge=0.35",
        rf"]{{1}}{{{total_slots}}}",
    ]

    month_titles = " ".join(
        rf"\gantttitle{{{latex_escape(label.split()[0] if span <= 2 else label)}}}{{{span}}}"
        for label, span in month_spans
    )
    lines.append(f"    {month_titles} \\\\")

    week_titles = " ".join(rf"\gantttitle{{S{w}}}{{2}}" for w in range(1, schedule.total_weeks + 1))
    lines.append(f"    {week_titles} \\\\")

    total_tasks = len(schedule.tasks)
    for idx, task in enumerate(schedule.tasks):
        s_slot, e_slot = task_to_halfweek_slots(task, schedule.project_start, total_slots)
        elem_name = f"t{task.task_id}"
        indent_cm = task.depth * 0.34
        indent_tex = rf"\hspace*{{{indent_cm:.2f}cm}}" if indent_cm > 0 else ""
        raw_title = f"{task.wbs} {task.name}"
        max_chars = max(36, 62 - task.depth * 3)
        if len(raw_title) > max_chars:
            raw_title = raw_title[: max_chars - 3].rstrip() + "..."
        label = f"{indent_tex}{latex_escape(raw_title)}"
        grp_idx = max(1, task.top_group_index)
        row_end = r" \\" if idx < total_tasks - 1 else ""

        if task.is_group:
            lines.append(
                rf"    \ganttgroup[name={elem_name}, group/.append style={{fill=ganttGrp{grp_idx}, draw=ganttGrp{grp_idx}}}]{{{label}}}{{{s_slot}}}{{{e_slot}}}{row_end}"
            )
        elif task.is_milestone:
            lines.append(rf"    \ganttmilestone[name={elem_name}]{{{label}}}{{{s_slot}}}{row_end}")
        else:
            lines.append(
                rf"    \ganttbar[name={elem_name}, bar/.append style={{fill=ganttBar{grp_idx}}}]{{{label}}}{{{s_slot}}}{{{e_slot}}}{row_end}"
            )

    group_ids = {t.task_id for t in schedule.tasks if t.is_group}
    for dep in schedule.dependencies:
        if dep.source_id in group_ids or dep.target_id in group_ids:
            continue
        link_type = GP_DEPEND_TYPES.get(dep.dep_type, "f-s")
        lines.append(rf"    \ganttlink[link type={link_type}]{{t{dep.source_id}}}{{t{dep.target_id}}}")

    lines.extend(
        [
            r"\end{ganttchart}%",
            r"}%",
            r"\ifdim\wd\ganttChartBox>\linewidth",
            r"  \sbox{\ganttChartBox}{\resizebox{\linewidth}{!}{\usebox{\ganttChartBox}}}%",
            r"\fi",
            r"\ifdim\ht\ganttChartBox>0.80\textheight",
            r"  \noindent\resizebox{!}{0.80\textheight}{\usebox{\ganttChartBox}}%",
            r"\else",
            r"  \noindent\usebox{\ganttChartBox}%",
            r"\fi",
            "",
        ]
    )
    return "\n".join(lines)


def render_legend_tex(schedule: ProjectSchedule) -> str:
    """Genera una leyenda LaTeX dinámica según los bloques raíz reales del cronograma."""
    groups = _collect_group_colors(schedule)
    items: list[str] = []
    for idx, name, _, _ in groups:
        short = name if len(name) <= 34 else name[:31].rstrip() + "..."
        items.append(rf"\textcolor{{ganttBar{idx}}}{{\rule{{1.0em}}{{0.55em}}}}~{idx}.~{latex_escape(short)}")

    if any(t.is_milestone for t in schedule.tasks):
        items.append(r"\tikz[baseline=-0.6ex]\node[diamond,fill=ganttHito,inner sep=1.6pt]{};~Hito (0 días)")

    joined = r"\hspace{0.9em}".join(items)
    return "\n".join(
        [
            "% Leyenda autogenerada por gan2latex.py — NO editar manualmente.",
            *_render_color_definitions(schedule),
            r"\noindent\footnotesize",
            rf"\textbf{{Leyenda:}}\hspace{{0.6em}}{joined}",
            "",
        ]
    )


def render_metadata_tex(schedule: ProjectSchedule, source_filename: str = "") -> str:
    end_inclusive = schedule.project_end_exclusive - dt.timedelta(days=1)
    leaf_count = sum(1 for t in schedule.tasks if not t.is_group and not t.is_milestone)
    milestone_count = sum(1 for t in schedule.tasks if t.is_milestone)
    return "\n".join(
        [
            "% Metadatos autogenerados por gan2latex.py — NO editar manualmente.",
            *_render_color_definitions(schedule),
            rf"\providecommand{{\PlanNombreProyecto}}{{}}",
            rf"\renewcommand{{\PlanNombreProyecto}}{{{latex_escape(schedule.name)}}}",
            rf"\providecommand{{\PlanArchivoFuente}}{{}}",
            rf"\renewcommand{{\PlanArchivoFuente}}{{{latex_escape(source_filename)}}}",
            rf"\providecommand{{\PlanFechaInicio}}{{}}",
            rf"\renewcommand{{\PlanFechaInicio}}{{{schedule.project_start.strftime('%d/%m/%Y')}}}",
            rf"\providecommand{{\PlanFechaFin}}{{}}",
            rf"\renewcommand{{\PlanFechaFin}}{{{end_inclusive.strftime('%d/%m/%Y')}}}",
            rf"\providecommand{{\PlanTotalSemanas}}{{}}",
            rf"\renewcommand{{\PlanTotalSemanas}}{{{schedule.total_weeks}}}",
            rf"\providecommand{{\PlanTotalDias}}{{}}",
            rf"\renewcommand{{\PlanTotalDias}}{{{schedule.total_days}}}",
            rf"\providecommand{{\PlanTotalActividades}}{{}}",
            rf"\renewcommand{{\PlanTotalActividades}}{{{leaf_count}}}",
            rf"\providecommand{{\PlanTotalHitos}}{{}}",
            rf"\renewcommand{{\PlanTotalHitos}}{{{milestone_count}}}",
            "",
        ]
    )


def convert_gan_to_latex(gan_path: Path, out_dir: Path, prefix: str | None = None) -> dict[str, Path]:
    """Ejecuta la conversión completa y escribe los fragmentos .tex en out_dir."""
    schedule = parse_gan_file(gan_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = prefix if prefix is not None else gan_path.stem

    outputs = {
        "metadata": out_dir / f"{slug}_meta.tex",
        "table": out_dir / f"{slug}_table.tex",
        "gantt": out_dir / f"{slug}_gantt.tex",
        "legend": out_dir / f"{slug}_legend.tex",
    }
    outputs["metadata"].write_text(render_metadata_tex(schedule, gan_path.name), encoding="utf-8")
    outputs["table"].write_text(render_wbs_table_tex(schedule), encoding="utf-8")
    outputs["gantt"].write_text(render_pgfgantt_tex(schedule), encoding="utf-8")
    outputs["legend"].write_text(render_legend_tex(schedule), encoding="utf-8")
    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convierte un archivo GanttProject (.gan) a tabla WBS, gráfico pgfgantt y leyenda en escala semanal."
    )
    parser.add_argument("gan_file", type=Path, help="Ruta al archivo .gan de entrada")
    parser.add_argument("--out-dir", type=Path, default=Path("build"), help="Directorio de salida .tex")
    parser.add_argument("--prefix", type=str, default=None, help="Prefijo de archivos (por defecto: nombre del .gan)")
    args = parser.parse_args()

    outputs = convert_gan_to_latex(args.gan_file, args.out_dir, prefix=args.prefix)
    print(f"[gan2latex] Generado correctamente desde {args.gan_file}:")
    for key, path in outputs.items():
        print(f"  - {key}: {path}")


if __name__ == "__main__":
    main()
