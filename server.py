#!/usr/bin/env python3
"""Local authoring server for the GitHub Pages family-tree template.

Run from this folder with: python3 server.py
It writes edits to data/family.json, uploads files to uploads/, and generates
one static HTML profile page per person under people/ for GitHub Pages.
"""
from __future__ import annotations

import base64
import html
import json
import math
import mimetypes
import os
import re
import sys
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "family.json"
PEOPLE_DIR = ROOT / "people"
UPLOADS_DIR = ROOT / "uploads"
MAX_STATE_BYTES = 8 * 1024 * 1024
MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # base64 expands a 16 MiB upload by about one third
PORT = int(os.environ.get("PORT", "8000"))

TRANSLIT = str.maketrans({
    "а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"yo","ж":"zh","з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh","ц":"ts","ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya",
    "А":"a","Б":"b","В":"v","Г":"g","Д":"d","Е":"e","Ё":"yo","Ж":"zh","З":"z","И":"i","Й":"y","К":"k","Л":"l","М":"m","Н":"n","О":"o","П":"p","Р":"r","С":"s","Т":"t","У":"u","Ф":"f","Х":"kh","Ц":"ts","Ч":"ch","Ш":"sh","Щ":"shch","Ъ":"","Ы":"y","Ь":"","Э":"e","Ю":"yu","Я":"ya",
})


def slugify(value: str) -> str:
    text = str(value or "person").translate(TRANSLIT).lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:70] or "person"


def normalize_state(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Ожидался объект семейного архива.")
    people = data.get("people")
    families = data.get("families")
    if not isinstance(people, dict) or not isinstance(families, dict):
        raise ValueError("В архиве должны быть списки людей и семей.")
    used = set()
    for key, person in people.items():
        if not isinstance(person, dict):
            people[key] = person = {}
        person["id"] = str(person.get("id") or key)
        person.setdefault("name", "Без имени")
        person.setdefault("gender", "unknown")
        for field in ("birth", "death", "birthPlace", "deathPlace", "residence", "occupation", "education", "rank", "awards", "burialPlace", "biography", "stories"):
            person.setdefault(field, "")
        person.setdefault("educationLevel", "unknown")
        if person.get("educationLevel") not in {"unknown", "absent", "primary", "secondary", "complete_secondary", "vocational", "higher"}:
            person["educationLevel"] = "unknown"
        for field in ("facts", "archives", "photos", "documents", "customFacts"):
            if not isinstance(person.get(field), list):
                person[field] = []
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(person.get("slug") or "")).strip("-_").lower()
        if not slug:
            suffix = re.sub(r"[^a-zA-Z0-9]", "", person["id"].lower())[:8] or uuid.uuid4().hex[:8]
            slug = f"{slugify(person['name'])}-{suffix}"
        candidate = slug
        serial = 2
        while candidate in used:
            candidate = f"{slug}-{serial}"
            serial += 1
        person["slug"] = candidate
        used.add(candidate)
    for key, family in families.items():
        if not isinstance(family, dict):
            families[key] = family = {}
        family["id"] = str(family.get("id") or key)
        family["parentIds"] = [str(x) for x in family.get("parentIds", []) if str(x) in people]
        family["children"] = [str(x) for x in family.get("children", []) if str(x) in people]
        for child_id in family["children"]:
            people[child_id].setdefault("parentFamilyId", family["id"])
    # Visual placement is independent from family relationships. Keep only finite
    # coordinates for people and existing family-route control points so a manual
    # canvas layout can safely travel with data/family.json and Git commits.
    layout = data.get("treeLayout")
    if isinstance(layout, dict):
        def layout_number(value):
            if isinstance(value, bool):
                return None
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return round(max(-50000, min(50000, number)), 2) if math.isfinite(number) else None

        positions = {}
        raw_positions = layout.get("positions") if isinstance(layout.get("positions"), dict) else {}
        for person_id, point in raw_positions.items():
            person_id = str(person_id)
            if person_id not in people or not isinstance(point, dict):
                continue
            x, y = layout_number(point.get("x")), layout_number(point.get("y"))
            if x is not None and y is not None:
                positions[person_id] = {"x": x, "y": y}
        family_ids = {str(family.get("id") or family_id) for family_id, family in families.items()}
        routes = {}
        raw_routes = layout.get("routes") if isinstance(layout.get("routes"), dict) else {}
        for family_id, point in raw_routes.items():
            family_id = str(family_id)
            if family_id not in family_ids or not isinstance(point, dict):
                continue
            x, y = layout_number(point.get("x")), layout_number(point.get("y"))
            if x is not None and y is not None:
                routes[family_id] = {"x": x, "y": y}
        data["treeLayout"] = {"version": 1, "positions": positions, "routes": routes}
    elif "treeLayout" in data:
        data.pop("treeLayout", None)
    if data.get("rootFamilyId") not in families:
        data["rootFamilyId"] = next(iter(families), "")
    if data.get("featuredPersonId") not in people:
        data["featuredPersonId"] = next(iter(people), "")
    return data


def read_state() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Не найден файл {DATA_FILE}")
    with DATA_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)
    data = normalize_state(data)
    generate_person_pages(data)
    return data


def write_state(data: dict) -> dict:
    data = normalize_state(data)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = DATA_FILE.with_suffix(".json.tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    temp_path.replace(DATA_FILE)
    generate_person_pages(data)
    return data


def profile_page(person: dict) -> str:
    person_id = html.escape(str(person.get("id", "")), quote=True)
    name = html.escape(str(person.get("name", "Карточка человека")), quote=True)
    return f'''<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f5f2ea">
  <meta name="description" content="Персональная карточка семейного архива: {name}">
  <title>{name} · Семейная летопись</title>
  <link rel="stylesheet" href="../styles.css">
  <script src="../app.js" defer></script>
</head>
<body class="profile-page" data-profile-id="{person_id}">
  <div class="site-shell">
    <header class="topbar profile-topbar">
      <a class="brand" href="../index.html" aria-label="Семейная летопись — к древу">
        <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 44 44" fill="none"><path d="M22 37V19M22 25C16 25 11 21 11 15c6 0 11 4 11 10Zm0-7c0-6 4-11 10-11 0 6-4 11-10 11Zm0 13c6 0 10-4 10-10-6 0-10 4-10 10ZM12 37h20" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></span>
        <span class="brand-copy"><strong>Семейная летопись</strong><small>карточка человека</small></span>
      </a>
      <div class="topbar-actions">
        <span class="save-state" id="saveState" aria-live="polite"><i></i> Загружаем архив…</span>
        <a class="back-to-tree" href="../index.html"><span aria-hidden="true">←</span> К семейному древу</a>
        <button class="mode-button" id="modeToggle" type="button" aria-pressed="false"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3 10s2.5-5 7-5 7 5 7 5-2.5 5-7 5-7-5-7-5Z"/><circle cx="10" cy="10" r="2"/></svg><span>Режим просмотра</span></button>
      </div>
    </header>
    <main class="profile-main" id="profileRoot" aria-live="polite"><div class="loading-state">Загружаем карточку человека…</div></main>
    <footer class="page-footer"><span>СЕМЕЙНАЯ ЛЕТОПИСЬ</span><span>Персональная карточка</span></footer>
  </div>
  <div class="toast" id="toast" role="status" aria-live="polite"></div>
</body>
</html>
'''


def generate_person_pages(data: dict) -> None:
    PEOPLE_DIR.mkdir(parents=True, exist_ok=True)
    for person in data.get("people", {}).values():
        slug = person.get("slug")
        if not slug:
            continue
        destination = PEOPLE_DIR / f"{slug}.html"
        destination.write_text(profile_page(person), encoding="utf-8")


def send_json(handler: SimpleHTTPRequestHandler, payload: dict, status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


class FamilyTreeHandler(SimpleHTTPRequestHandler):
    server_version = "FamilyArchive/1.0"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            try:
                send_json(self, {"state": read_state()})
            except Exception as exc:
                send_json(self, {"error": str(exc)}, 500)
            return
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            self.handle_state_save()
            return
        if path == "/api/upload":
            self.handle_upload()
            return
        send_json(self, {"error": "Неизвестный API-маршрут."}, 404)

    def read_json_body(self, max_bytes: int) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            raise ValueError("Пустой запрос.")
        if length > max_bytes:
            raise ValueError("Слишком большой запрос.")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Ожидался JSON-объект.")
        return data

    def handle_state_save(self):
        try:
            payload = self.read_json_body(MAX_STATE_BYTES)
            data = payload.get("state", payload)
            saved = write_state(data)
            send_json(self, {"ok": True, "state": saved})
        except (ValueError, json.JSONDecodeError) as exc:
            send_json(self, {"error": str(exc)}, 400)
        except Exception as exc:
            send_json(self, {"error": f"Не удалось сохранить архив: {exc}"}, 500)

    def handle_upload(self):
        try:
            payload = self.read_json_body(MAX_UPLOAD_BYTES)
            original_name = Path(str(payload.get("name") or "file")).name
            original_name = re.sub(r"[\\/\x00-\x1f]+", "_", original_name).strip(" .") or "file"
            original_name = original_name[:140]
            mime_type = str(payload.get("mimeType") or "application/octet-stream")[:120]
            encoded = str(payload.get("data") or "")
            if not encoded:
                raise ValueError("Файл пустой или не передан.")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except Exception as exc:
                raise ValueError("Не удалось прочитать содержимое файла.") from exc
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("Размер файла превышает лимит 16 МБ.")
            extension = Path(original_name).suffix[:16]
            stored_name = f"{uuid.uuid4().hex}{extension}"
            UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
            (UPLOADS_DIR / stored_name).write_bytes(raw)
            file_info = {
                "id": stored_name.split(".", 1)[0],
                "name": original_name,
                "mimeType": mime_type,
                "size": len(raw),
                "url": f"/uploads/{stored_name}",
            }
            send_json(self, {"ok": True, "file": file_info}, 201)
        except (ValueError, json.JSONDecodeError) as exc:
            send_json(self, {"error": str(exc)}, 400)
        except Exception as exc:
            send_json(self, {"error": f"Не удалось сохранить файл: {exc}"}, 500)

    def guess_type(self, path):
        # Don't let uploaded HTML or scripts execute in the site origin.
        mime_type = super().guess_type(path)
        try:
            local_path = Path(path).resolve()
            local_path.relative_to(UPLOADS_DIR.resolve())
            if mime_type in {"text/html", "application/javascript", "text/javascript", "image/svg+xml", "application/xhtml+xml"}:
                return "application/octet-stream"
        except (ValueError, OSError):
            pass
        return mime_type

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PEOPLE_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    state = read_state()
    write_state(state)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), FamilyTreeHandler)
    print(f"Семейная летопись доступна на http://0.0.0.0:{PORT}")
    print(f"Создано персональных HTML-страниц: {len(state.get('people', {}))} (папка people/)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
