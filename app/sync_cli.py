#!/usr/bin/env python3
"""Cliente ligero de sincronización (pull/push) entre un repo local y una instancia remota de Gantt Studio."""

from __future__ import annotations

import argparse
import base64
import fnmatch
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from gan2latex import convert_gan_to_latex  # noqa: E402
from server import compile_project_pdf  # noqa: E402


def _auth_header(user: str | None, password: str | None) -> dict[str, str]:
    if not user:
        return {}
    token = base64.b64encode(f"{user}:{password or ''}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _etag_file(out_dir: Path, slug: str) -> Path:
    return out_dir / ".gantt-sync" / f"{slug}.etag"


def _pull_single_slug(
    base_url: str,
    slug: str,
    out_path: Path,
    build_dir: Path | None,
    headers: dict[str, str],
    compile_pdf: bool,
) -> bool:
    url = f"{base_url}/api/projects/{slug}/gan"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            etag = (resp.headers.get("ETag") or "").strip('"')
    except urllib.error.HTTPError as err:
        print(f"[sync] Error HTTP {err.code} en {slug}: {err.read().decode('utf-8', errors='ignore')}", file=sys.stderr)
        return False
    except Exception as exc:
        print(f"[sync] Error de conexión con {url}: {exc}", file=sys.stderr)
        return False

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)

    if etag:
        ef = _etag_file(out_path.parent, slug)
        ef.parent.mkdir(parents=True, exist_ok=True)
        ef.write_text(etag, encoding="utf-8")

    if build_dir:
        convert_gan_to_latex(out_path, build_dir, prefix=slug)

    print(f"[sync] Pull OK: {slug}.gan (ETag: {etag or 'n/a'})")

    if compile_pdf:
        ok, pdf_path, log_tail = compile_project_pdf(out_path.parent, slug)
        if not ok or pdf_path is None:
            print(f"[sync] Error al compilar PDF de {slug}:\n{log_tail}", file=sys.stderr)
            return False
        print(f"[sync] PDF OK: {pdf_path.relative_to(out_path.parent)}")

    return True


def cmd_pull(args: argparse.Namespace) -> int:
    base_url = args.remote.rstrip("/")
    headers = _auth_header(args.user, args.password)
    out_dir: Path = args.out_dir.resolve()
    build_dir: Path | None = (out_dir / args.build_dir) if args.build_dir and not args.build_dir.is_absolute() else args.build_dir

    # Modo explícito de un solo slug (--slug)
    if args.slug:
        out_path = args.out if args.out else (out_dir / f"{args.slug}.gan")
        ok = _pull_single_slug(base_url, args.slug, out_path.resolve(), build_dir, headers, args.pdf)
        return 0 if ok else 1

    # Modo automático multi-archivo: consulta /api/projects y filtra con --match
    list_url = f"{base_url}/api/projects"
    req = urllib.request.Request(list_url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        print(f"[sync] Error HTTP {err.code} al listar proyectos: {err.read().decode('utf-8', errors='ignore')}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[sync] Error de conexión con {list_url}: {exc}", file=sys.stderr)
        return 1

    pattern = args.match or "*"
    slugs = [p["slug"] for p in payload.get("projects", []) if fnmatch.fnmatch(p["slug"], pattern)]
    if not slugs:
        print(f"[sync] No hay cronogramas remotos que coincidan con '{pattern}'.", file=sys.stderr)
        return 1

    all_ok = True
    for slug in slugs:
        ok = _pull_single_slug(base_url, slug, out_dir / f"{slug}.gan", build_dir, headers, args.pdf)
        if not ok:
            all_ok = False
    return 0 if all_ok else 1


def cmd_push(args: argparse.Namespace) -> int:
    in_path: Path = args.file
    if not in_path.is_file():
        print(f"[sync] No existe {in_path}", file=sys.stderr)
        return 1

    slug = args.slug or in_path.stem
    base_url = args.remote.rstrip("/")
    url = f"{base_url}/api/projects/{slug}/gan"
    headers = {
        "Content-Type": "application/xml; charset=utf-8",
        **_auth_header(args.user, args.password),
    }

    ef = _etag_file(in_path.parent, slug)
    if not args.force and ef.is_file():
        headers["If-Match"] = f'"{ef.read_text(encoding="utf-8").strip()}"'

    req = urllib.request.Request(url, data=in_path.read_bytes(), headers=headers, method="PUT")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            new_etag = payload.get("etag") or (resp.headers.get("ETag") or "").strip('"')
    except urllib.error.HTTPError as err:
        body = err.read().decode("utf-8", errors="ignore")
        print(f"[sync] Error HTTP {err.code}: {body}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[sync] Error de conexión con {url}: {exc}", file=sys.stderr)
        return 1

    if new_etag:
        ef.parent.mkdir(parents=True, exist_ok=True)
        ef.write_text(new_etag, encoding="utf-8")

    print(f"[sync] Push OK: {in_path} -> {url} (ETag: {new_etag})")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Sincroniza archivos .gan con una instancia remota de Gantt Studio.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", help="Descarga uno o todos los .gan remotos y regenera los .tex/.pdf locales")
    p_pull.add_argument("--remote", required=True, help="URL base de Gantt Studio remoto (ej. https://gantt.midominio.com)")
    p_pull.add_argument("--slug", default="", help="Slug específico (si se omite, descarga todos los que coincidan con --match)")
    p_pull.add_argument("--match", default="*", help="Patrón glob para filtrar slugs remotos (por defecto: '*')")
    p_pull.add_argument("--out", type=Path, default=None, help="Ruta local de salida (solo si se usa --slug)")
    p_pull.add_argument("--out-dir", type=Path, default=Path("."), help="Directorio local donde guardar los .gan (por defecto: '.')")
    p_pull.add_argument("--build-dir", type=Path, default=Path("build"), help="Directorio de salida LaTeX/PDF")
    p_pull.add_argument("--pdf", action="store_true", help="Compila automáticamente el PDF por cada cronograma descargado")
    p_pull.add_argument("--user", default="", help="Usuario Basic Auth (opcional)")
    p_pull.add_argument("--password", default="", help="Contraseña Basic Auth (opcional)")
    p_pull.set_defaults(func=cmd_pull)

    p_push = sub.add_parser("push", help="Sube un .gan local al servidor remoto verificando ETag")
    p_push.add_argument("--remote", required=True, help="URL base de Gantt Studio remoto")
    p_push.add_argument("--slug", default="", help="Slug remoto (por defecto: nombre del archivo sin .gan)")
    p_push.add_argument("--file", type=Path, required=True, help="Archivo .gan local a subir")
    p_push.add_argument("--force", action="store_true", help="Ignorar verificación de conflicto ETag")
    p_push.add_argument("--user", default="", help="Usuario Basic Auth (opcional)")
    p_push.add_argument("--password", default="", help="Contraseña Basic Auth (opcional)")
    p_push.set_defaults(func=cmd_push)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
