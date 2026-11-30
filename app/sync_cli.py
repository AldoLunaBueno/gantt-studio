#!/usr/bin/env python3
"""Cliente ligero de sincronización (pull/push) entre un repo local y una instancia remota de Gantt Studio."""

from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from gan2latex import convert_gan_to_latex  # noqa: E402


def _auth_header(user: str | None, password: str | None) -> dict[str, str]:
    if not user:
        return {}
    token = base64.b64encode(f"{user}:{password or ''}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def _etag_file(out_path: Path, slug: str) -> Path:
    return out_path.parent / ".gantt-sync" / f"{slug}.etag"


def cmd_pull(args: argparse.Namespace) -> int:
    base_url = args.remote.rstrip("/")
    url = f"{base_url}/api/projects/{args.slug}/gan"
    req = urllib.request.Request(url, headers=_auth_header(args.user, args.password), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            etag = (resp.headers.get("ETag") or "").strip('"')
    except urllib.error.HTTPError as err:
        print(f"[sync] Error HTTP {err.code}: {err.read().decode('utf-8', errors='ignore')}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[sync] Error de conexión con {url}: {exc}", file=sys.stderr)
        return 1

    out_path: Path = args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)

    if etag:
        ef = _etag_file(out_path, args.slug)
        ef.parent.mkdir(parents=True, exist_ok=True)
        ef.write_text(etag, encoding="utf-8")

    if args.build_dir:
        convert_gan_to_latex(out_path, args.build_dir, prefix=args.slug)

    print(f"[sync] Pull completado: {url} -> {out_path} (ETag: {etag or 'n/a'})")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    in_path: Path = args.file
    if not in_path.is_file():
        print(f"[sync] No existe {in_path}", file=sys.stderr)
        return 1

    base_url = args.remote.rstrip("/")
    url = f"{base_url}/api/projects/{args.slug}/gan"
    headers = {
        "Content-Type": "application/xml; charset=utf-8",
        **_auth_header(args.user, args.password),
    }

    ef = _etag_file(in_path, args.slug)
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

    print(f"[sync] Push completado: {in_path} -> {url} (ETag: {new_etag})")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Sincroniza archivos .gan con una instancia remota de Gantt Studio.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", help="Descarga el .gan remoto y regenera los .tex locales")
    p_pull.add_argument("--remote", required=True, help="URL base de Gantt Studio remoto (ej. https://gantt.midominio.com)")
    p_pull.add_argument("--slug", required=True, help="Identificador del cronograma (sin .gan)")
    p_pull.add_argument("--out", type=Path, required=True, help="Ruta local de salida del .gan")
    p_pull.add_argument("--build-dir", type=Path, default=Path("build"), help="Directorio de salida LaTeX")
    p_pull.add_argument("--user", default="", help="Usuario Basic Auth (opcional)")
    p_pull.add_argument("--password", default="", help="Contraseña Basic Auth (opcional)")
    p_pull.set_defaults(func=cmd_pull)

    p_push = sub.add_parser("push", help="Sube el .gan local al servidor remoto verificando ETag")
    p_push.add_argument("--remote", required=True, help="URL base de Gantt Studio remoto")
    p_push.add_argument("--slug", required=True, help="Identificador del cronograma (sin .gan)")
    p_push.add_argument("--file", type=Path, required=True, help="Archivo .gan local a subir")
    p_push.add_argument("--force", action="store_true", help="Ignorar verificación de conflicto ETag")
    p_push.add_argument("--user", default="", help="Usuario Basic Auth (opcional)")
    p_push.add_argument("--password", default="", help="Contraseña Basic Auth (opcional)")
    p_push.set_defaults(func=cmd_push)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
