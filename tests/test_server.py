"""Pruebas unitarias para el servidor multi-diagrama, backups, ETag y MSPDI."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "app"))

from server import GanttStudioHandler, create_starter_gan, export_mspdi_xml, file_etag  # noqa: E402


def _start_test_server(workspace: Path) -> tuple[ThreadingHTTPServer, str]:
    GanttStudioHandler.workspace = workspace
    srv = ThreadingHTTPServer(("127.0.0.1", 0), GanttStudioHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


def test_multi_project_api_backups_and_etag_conflict(tmp_path: Path) -> None:
    srv, base = _start_test_server(tmp_path)
    try:
        # 1. Crear proyecto nuevo vía POST /api/projects
        req = urllib.request.Request(
            f"{base}/api/projects",
            data=json.dumps({"name": "Proyecto Alpha", "slug": "alpha"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 201
            created = json.loads(resp.read().decode("utf-8"))
            assert created["project"]["slug"] == "alpha"

        # 2. Listar proyectos
        with urllib.request.urlopen(f"{base}/api/projects") as resp:
            projects = json.loads(resp.read().decode("utf-8"))["projects"]
            assert [p["slug"] for p in projects] == ["alpha"]

        # 3. Guardar cambios genera backup rotativo y actualiza .tex
        model = created["project"]
        model["tasks"][0]["color"] = "#9A3412"
        save_req = urllib.request.Request(
            f"{base}/api/projects/alpha",
            data=json.dumps(model).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(save_req) as resp:
            assert resp.status == 200
            saved = json.loads(resp.read().decode("utf-8"))
            new_etag = saved["schedule"]["etag"]

        backups = list((tmp_path / ".gantt-backups").glob("alpha_*.gan"))
        assert len(backups) == 1
        assert (tmp_path / "build" / "alpha_gantt.tex").is_file()

        # 4. PUT /gan con ETag obsoleto debe devolver 409 Conflict
        raw_xml = (tmp_path / "alpha.gan").read_bytes()
        bad_put = urllib.request.Request(
            f"{base}/api/projects/alpha/gan",
            data=raw_xml,
            headers={"Content-Type": "application/xml", "If-Match": '"stale-etag"'},
            method="PUT",
        )
        try:
            urllib.request.urlopen(bad_put)
            assert False, "Se esperaba 409 Conflict"
        except urllib.error.HTTPError as err:
            assert err.code == 409

        # 5. PUT /gan con ETag correcto debe devolver 200 OK
        good_put = urllib.request.Request(
            f"{base}/api/projects/alpha/gan",
            data=raw_xml,
            headers={"Content-Type": "application/xml", "If-Match": f'"{new_etag}"'},
            method="PUT",
        )
        with urllib.request.urlopen(good_put) as resp:
            assert resp.status == 200
            assert file_etag(tmp_path / "alpha.gan") == new_etag
    finally:
        srv.shutdown()
        srv.server_close()


def test_mspdi_export_valid_xml(tmp_path: Path) -> None:
    gan_path = tmp_path / "sample.gan"
    create_starter_gan(gan_path, "Proyecto Demo", "2026-04-01")
    xml_bytes = export_mspdi_xml(gan_path)
    root = ET.fromstring(xml_bytes)
    ns = {"p": "http://schemas.microsoft.com/project"}
    assert root.tag == "{http://schemas.microsoft.com/project}Project"
    tasks = root.findall("./p:Tasks/p:Task", ns)
    assert len(tasks) == 9  # 1 root + 2 groups + 4 tasks + 2 milestones


def test_hierarchy_move_indent_outdent_roundtrip(tmp_path: Path) -> None:
    from server import gan_to_json_model, save_json_model_to_gan

    gan_path = tmp_path / "jerarquia.gan"
    create_starter_gan(gan_path, "Prueba Jerarquía", "2026-04-01")
    model = gan_to_json_model(gan_path)

    # Mover la tarea "12" (Diseño técnico) fuera de Fase 1 -> dentro de Fase 2 como primera subactividad,
    # e indentar "22" (Pruebas) dentro de "21" (Desarrollo principal)
    tasks_by_id = {t["id"]: t for t in model["tasks"]}
    tasks_by_id["12"]["parentId"] = "2"
    tasks_by_id["22"]["parentId"] = "21"

    # Reordenar hermanos en Fase 2: ["12", "21", "22", "23"]
    ordered_ids = ["1", "11", "13", "2", "12", "21", "22", "23"]
    model["tasks"] = [tasks_by_id[tid] for tid in ordered_ids]
    # Limpiar dependencia ancestro->descendiente (21 -> 22 ahora es padre->hijo)
    model["dependencies"] = [
        d for d in model["dependencies"] if not (d["from"] == "21" and d["to"] == "22")
    ]

    save_json_model_to_gan(model, gan_path)
    reloaded = gan_to_json_model(gan_path)

    wbs_by_id = {t["id"]: t["wbs"] for t in reloaded["tasks"]}
    assert wbs_by_id == {
        "1": "1",
        "11": "1.1",
        "13": "1.2",
        "2": "2",
        "12": "2.1",
        "21": "2.2",
        "22": "2.2.1",
        "23": "2.3",
    }

    xml_bytes = export_mspdi_xml(gan_path)
    root = ET.fromstring(xml_bytes)
    ns = {"p": "http://schemas.microsoft.com/project"}
    outline_by_name = {
        t.findtext("p:Name", default="", namespaces=ns): t.findtext("p:OutlineNumber", default="", namespaces=ns)
        for t in root.findall("./p:Tasks/p:Task", ns)
    }
    assert outline_by_name["Diseño técnico y validación"] == "2.1"
    assert outline_by_name["Pruebas integrales y entrega"] == "2.2.1"


def test_sync_cli_multi_file_pull_with_match(tmp_path: Path) -> None:
    import argparse
    from sync_cli import cmd_pull

    remote_ws = tmp_path / "remote"
    local_ws = tmp_path / "local"
    remote_ws.mkdir()
    local_ws.mkdir()

    create_starter_gan(remote_ws / "cronograma_a.gan", "Cronograma A", "2026-04-01")
    create_starter_gan(remote_ws / "cronograma_b.gan", "Cronograma B", "2026-04-01")
    create_starter_gan(remote_ws / "tesis_personal.gan", "Tesis", "2026-04-01")

    srv, base = _start_test_server(remote_ws)
    try:
        args = argparse.Namespace(
            remote=base,
            slug="",
            match="cronograma_*",
            out=None,
            out_dir=local_ws,
            build_dir=Path("build"),
            pdf=False,
            user="",
            password="",
        )
        rc = cmd_pull(args)
        assert rc == 0
        assert (local_ws / "cronograma_a.gan").is_file()
        assert (local_ws / "cronograma_b.gan").is_file()
        assert not (local_ws / "tesis_personal.gan").exists()
        assert (local_ws / "build" / "cronograma_a_gantt.tex").is_file()
        assert (local_ws / "build" / "cronograma_b_gantt.tex").is_file()
    finally:
        srv.shutdown()
        srv.server_close()
