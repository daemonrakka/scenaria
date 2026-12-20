"""ScenarIA FastAPI application: REST API, Ollama 2B coherence, n8n webhook publishing, and PWA frontend."""

from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.auth import AuthManager
from app.config import BASE_DIR, Settings, load_settings
from app.database import db_session, parse_block_ids, parse_tags, slugify, utc_now_iso
from app.init_db import init_and_seed
from app.prompt_utils import (
    assemble_raw_prompt,
    build_ollama_user_message,
    clean_ai_output,
    get_system_prompt,
)

FRONTEND_DIR = BASE_DIR / "frontend"


# ---------- Pydantic Schemas ----------


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=256)


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    order_index: Optional[int] = None


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    order_index: Optional[int] = None


class BlockCreate(BaseModel):
    category_id: int
    label: str = Field(..., min_length=1, max_length=140)
    value: str = Field(..., min_length=1, max_length=2000)
    tags: list[str] | str = Field(default_factory=list)


class BlockUpdate(BaseModel):
    category_id: Optional[int] = None
    label: Optional[str] = Field(None, min_length=1, max_length=140)
    value: Optional[str] = Field(None, min_length=1, max_length=2000)
    tags: Optional[list[str] | str] = None


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=160)
    description: Optional[str] = Field(None, max_length=1000)


SceneStatus = Literal["Brouillon", "Généré", "Publié"]


class SceneCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    selected_block_ids: list[int] = Field(default_factory=list)
    raw_prompt: str = Field(default="", max_length=10000)
    final_prompt: str = Field(default="", max_length=10000)
    status: SceneStatus = "Brouillon"


class SceneUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    selected_block_ids: Optional[list[int]] = None
    raw_prompt: Optional[str] = Field(None, max_length=10000)
    final_prompt: Optional[str] = Field(None, max_length=10000)
    status: Optional[SceneStatus] = None


class EnhanceRequest(BaseModel):
    raw_prompt: str = Field(default="", max_length=10000)
    selected_block_ids: list[int] = Field(default_factory=list)
    language: Literal["en", "fr"] = "en"
    scene_id: Optional[int] = None


class PublishOverrideRequest(BaseModel):
    title: Optional[str] = None
    selected_block_ids: Optional[list[int]] = None
    raw_prompt: Optional[str] = None
    final_prompt: Optional[str] = None


# ---------- Row Serializers ----------


def serialize_category(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "order_index": row["order_index"],
        "is_custom": bool(row["is_custom"]),
        "block_count": row["block_count"] if "block_count" in row.keys() else 0,
    }


def serialize_block(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "category_id": row["category_id"],
        "label": row["label"],
        "value": row["value"],
        "tags": parse_tags(row["tags"]),
        "created_at": row["created_at"],
    }


def serialize_project(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "scene_count": row["scene_count"] if "scene_count" in row.keys() else 0,
    }


def serialize_scene(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "title": row["title"],
        "selected_block_ids": parse_block_ids(row["selected_block_ids"]),
        "raw_prompt": row["raw_prompt"],
        "final_prompt": row["final_prompt"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def fetch_blocks_grouped_by_category(
    conn: sqlite3.Connection, block_ids: list[int]
) -> tuple[dict[str, list[str]], list[str]]:
    """Return ({category_name: [value, ...]}, ordered_values) preserving category order and block selection order."""
    if not block_ids:
        return {}, []
    placeholders = ",".join("?" for _ in block_ids)
    rows = conn.execute(
        f"""
        SELECT b.id, b.value, c.name AS category_name, c.order_index, c.id AS category_id
        FROM blocks b
        JOIN categories c ON c.id = b.category_id
        WHERE b.id IN ({placeholders})
        ORDER BY c.order_index ASC, c.id ASC, b.id ASC
        """,
        tuple(block_ids),
    ).fetchall()

    # Preserve selection order within each category
    rank = {bid: idx for idx, bid in enumerate(block_ids)}
    rows_sorted = sorted(rows, key=lambda r: (r["order_index"], r["category_id"], rank.get(r["id"], 999999)))

    grouped: dict[str, list[str]] = {}
    ordered_values: list[str] = []
    for row in rows_sorted:
        cat_name = row["category_name"]
        val = row["value"]
        grouped.setdefault(cat_name, []).append(val)
        ordered_values.append(val)
    return grouped, ordered_values


# ---------- App Factory ----------


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    cfg = custom_settings or load_settings()
    auth = AuthManager(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_and_seed(cfg.db_path)
        yield

    app = FastAPI(
        title="ScenarIA API",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    def require_auth(request: Request) -> None:
        auth.require_auth(request)

    # ---------- Health ----------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    # ---------- Auth ----------

    @app.get("/api/auth/me")
    def auth_me(request: Request) -> dict[str, Any]:
        authenticated = auth.is_authenticated(request)
        if not authenticated:
            return {
                "authenticated": False,
                "auth_configured": auth.is_configured,
            }
        # Only expose non-secret capabilities/labels to authenticated UI
        model_short = cfg.ollama_model.split("/")[-1] if cfg.ollama_model else "non configuré"
        return {
            "authenticated": True,
            "auth_configured": auth.is_configured,
            "ollama_configured": bool(cfg.ollama_base_url and cfg.ollama_model),
            "ollama_model_label": model_short,
            "n8n_configured": bool(cfg.n8n_webhook_url),
        }

    @app.post("/api/auth/login")
    def auth_login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
        if not auth.is_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="ADMIN_PASSWORD ou ADMIN_PASSWORD_HASH non configuré côté serveur (.env).",
            )
        auth.check_rate_limit(request)
        if not auth.verify_password(payload.password):
            auth.record_failure(request)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Mot de passe incorrect.",
            )
        auth.clear_failures(request)
        token = auth.create_session_token()
        auth.set_session_cookie(response, request, token)
        return {"ok": True, "authenticated": True}

    @app.post("/api/auth/logout")
    def auth_logout(response: Response) -> dict[str, Any]:
        auth.clear_session_cookie(response)
        return {"ok": True}

    # ---------- Categories ----------

    @app.get("/api/categories", dependencies=[Depends(require_auth)])
    def list_categories() -> list[dict[str, Any]]:
        with db_session(cfg.db_path) as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(b.id) AS block_count
                FROM categories c
                LEFT JOIN blocks b ON b.category_id = c.id
                GROUP BY c.id
                ORDER BY c.order_index ASC, c.id ASC
                """
            ).fetchall()
            return [serialize_category(r) for r in rows]

    @app.post("/api/categories", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_auth)])
    def create_category(payload: CategoryCreate) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Le nom de la catégorie est requis.")
        base_slug = slugify(name)
        with db_session(cfg.db_path) as conn:
            slug = base_slug
            suffix = 2
            while conn.execute("SELECT 1 FROM categories WHERE slug = ?", (slug,)).fetchone():
                slug = f"{base_slug}-{suffix}"
                suffix += 1
            if payload.order_index is None:
                max_order = conn.execute("SELECT COALESCE(MAX(order_index), 0) FROM categories").fetchone()[0]
                order_index = int(max_order) + 1
            else:
                order_index = payload.order_index
            cur = conn.execute(
                "INSERT INTO categories (name, slug, order_index, is_custom) VALUES (?, ?, ?, 1)",
                (name, slug, order_index),
            )
            row = conn.execute(
                "SELECT c.*, 0 AS block_count FROM categories c WHERE c.id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return serialize_category(row)

    @app.patch("/api/categories/{category_id}", dependencies=[Depends(require_auth)])
    def update_category(category_id: int, payload: CategoryUpdate) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Catégorie introuvable.")
            new_name = payload.name.strip() if payload.name is not None else existing["name"]
            if not new_name:
                raise HTTPException(status_code=400, detail="Le nom de la catégorie ne peut pas être vide.")
            new_order = payload.order_index if payload.order_index is not None else existing["order_index"]
            conn.execute(
                "UPDATE categories SET name = ?, order_index = ? WHERE id = ?",
                (new_name, new_order, category_id),
            )
            row = conn.execute(
                """
                SELECT c.*, COUNT(b.id) AS block_count
                FROM categories c
                LEFT JOIN blocks b ON b.category_id = c.id
                WHERE c.id = ?
                GROUP BY c.id
                """,
                (category_id,),
            ).fetchone()
            return serialize_category(row)

    @app.delete("/api/categories/{category_id}", dependencies=[Depends(require_auth)])
    def delete_category(category_id: int) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Catégorie introuvable.")
            if not existing["is_custom"]:
                raise HTTPException(
                    status_code=400,
                    detail="Les catégories de base ne peuvent pas être supprimées (uniquement les catégories personnalisées).",
                )
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            return {"ok": True, "deleted_id": category_id}

    # ---------- Blocks (Global Shared Pool) ----------

    @app.get("/api/blocks", dependencies=[Depends(require_auth)])
    def list_blocks(
        category_id: Optional[int] = Query(default=None),
        tag: Optional[str] = Query(default=None),
        q: Optional[str] = Query(default=None),
    ) -> list[dict[str, Any]]:
        with db_session(cfg.db_path) as conn:
            sql = "SELECT * FROM blocks WHERE 1=1"
            params: list[Any] = []
            if category_id is not None:
                sql += " AND category_id = ?"
                params.append(category_id)
            sql += " ORDER BY category_id ASC, id DESC"
            rows = conn.execute(sql, tuple(params)).fetchall()

        blocks = [serialize_block(r) for r in rows]
        if tag:
            tag_lower = tag.strip().lower()
            blocks = [b for b in blocks if any(t.lower() == tag_lower for t in b["tags"])]
        if q:
            q_lower = q.strip().lower()
            blocks = [
                b
                for b in blocks
                if q_lower in b["label"].lower()
                or q_lower in b["value"].lower()
                or any(q_lower in t.lower() for t in b["tags"])
            ]
        return blocks

    @app.get("/api/tags", dependencies=[Depends(require_auth)])
    def list_tags() -> list[dict[str, Any]]:
        counts: dict[str, dict[str, Any]] = {}
        with db_session(cfg.db_path) as conn:
            rows = conn.execute("SELECT tags FROM blocks").fetchall()
        for row in rows:
            for t in parse_tags(row["tags"]):
                key = t.lower()
                if key not in counts:
                    counts[key] = {"tag": t, "count": 0}
                counts[key]["count"] += 1
        return sorted(counts.values(), key=lambda x: (-x["count"], x["tag"].lower()))

    @app.post("/api/blocks", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_auth)])
    def create_block(payload: BlockCreate) -> dict[str, Any]:
        label = payload.label.strip()
        value = payload.value.strip()
        if not label or not value:
            raise HTTPException(status_code=400, detail="Le libellé et la description de la brique sont requis.")
        tags = parse_tags(payload.tags)
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            cat = conn.execute("SELECT id FROM categories WHERE id = ?", (payload.category_id,)).fetchone()
            if not cat:
                raise HTTPException(status_code=404, detail="Catégorie introuvable.")
            cur = conn.execute(
                "INSERT INTO blocks (category_id, label, value, tags, created_at) VALUES (?, ?, ?, ?, ?)",
                (payload.category_id, label, value, json.dumps(tags, ensure_ascii=False), now),
            )
            row = conn.execute("SELECT * FROM blocks WHERE id = ?", (cur.lastrowid,)).fetchone()
            return serialize_block(row)

    @app.patch("/api/blocks/{block_id}", dependencies=[Depends(require_auth)])
    def update_block(block_id: int, payload: BlockUpdate) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Brique introuvable.")
            category_id = payload.category_id if payload.category_id is not None else existing["category_id"]
            if payload.category_id is not None:
                cat = conn.execute("SELECT id FROM categories WHERE id = ?", (category_id,)).fetchone()
                if not cat:
                    raise HTTPException(status_code=404, detail="Catégorie introuvable.")
            label = payload.label.strip() if payload.label is not None else existing["label"]
            value = payload.value.strip() if payload.value is not None else existing["value"]
            if not label or not value:
                raise HTTPException(status_code=400, detail="Le libellé et la description ne peuvent pas être vides.")
            tags = parse_tags(payload.tags) if payload.tags is not None else parse_tags(existing["tags"])
            conn.execute(
                "UPDATE blocks SET category_id = ?, label = ?, value = ?, tags = ? WHERE id = ?",
                (category_id, label, value, json.dumps(tags, ensure_ascii=False), block_id),
            )
            row = conn.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()
            return serialize_block(row)

    @app.delete("/api/blocks/{block_id}", dependencies=[Depends(require_auth)])
    def delete_block(block_id: int) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT id FROM blocks WHERE id = ?", (block_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Brique introuvable.")
            conn.execute("DELETE FROM blocks WHERE id = ?", (block_id,))
            return {"ok": True, "deleted_id": block_id}

    # ---------- Projects ----------

    @app.get("/api/projects", dependencies=[Depends(require_auth)])
    def list_projects() -> list[dict[str, Any]]:
        with db_session(cfg.db_path) as conn:
            rows = conn.execute(
                """
                SELECT p.*, COUNT(s.id) AS scene_count
                FROM projects p
                LEFT JOIN scenes s ON s.project_id = p.id
                GROUP BY p.id
                ORDER BY p.updated_at DESC, p.id DESC
                """
            ).fetchall()
            return [serialize_project(r) for r in rows]

    @app.post("/api/projects", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_auth)])
    def create_project(payload: ProjectCreate) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Le nom du projet est requis.")
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO projects (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (name, payload.description.strip(), now, now),
            )
            row = conn.execute(
                "SELECT p.*, 0 AS scene_count FROM projects p WHERE p.id = ?",
                (cur.lastrowid,),
            ).fetchone()
            return serialize_project(row)

    @app.patch("/api/projects/{project_id}", dependencies=[Depends(require_auth)])
    def update_project(project_id: int, payload: ProjectUpdate) -> dict[str, Any]:
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Projet introuvable.")
            name = payload.name.strip() if payload.name is not None else existing["name"]
            if not name:
                raise HTTPException(status_code=400, detail="Le nom du projet ne peut pas être vide.")
            desc = payload.description.strip() if payload.description is not None else existing["description"]
            conn.execute(
                "UPDATE projects SET name = ?, description = ?, updated_at = ? WHERE id = ?",
                (name, desc, now, project_id),
            )
            row = conn.execute(
                """
                SELECT p.*, COUNT(s.id) AS scene_count
                FROM projects p
                LEFT JOIN scenes s ON s.project_id = p.id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (project_id,),
            ).fetchone()
            return serialize_project(row)

    @app.delete("/api/projects/{project_id}", dependencies=[Depends(require_auth)])
    def delete_project(project_id: int) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Projet introuvable.")
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return {"ok": True, "deleted_id": project_id}

    # ---------- Scenes ----------

    @app.get("/api/projects/{project_id}/scenes", dependencies=[Depends(require_auth)])
    def list_project_scenes(project_id: int) -> list[dict[str, Any]]:
        with db_session(cfg.db_path) as conn:
            proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise HTTPException(status_code=404, detail="Projet introuvable.")
            rows = conn.execute(
                "SELECT * FROM scenes WHERE project_id = ? ORDER BY updated_at DESC, id DESC",
                (project_id,),
            ).fetchall()
            return [serialize_scene(r) for r in rows]

    @app.get("/api/scenes/{scene_id}", dependencies=[Depends(require_auth)])
    def get_scene(scene_id: int) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Scène introuvable.")
            return serialize_scene(row)

    @app.post(
        "/api/projects/{project_id}/scenes",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_auth)],
    )
    def create_scene(project_id: int, payload: SceneCreate) -> dict[str, Any]:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Le titre de la scène est requis.")
        block_ids = parse_block_ids(payload.selected_block_ids)
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            proj = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise HTTPException(status_code=404, detail="Projet introuvable.")
            raw_prompt = payload.raw_prompt
            if not raw_prompt and block_ids:
                _, ordered_vals = fetch_blocks_grouped_by_category(conn, block_ids)
                raw_prompt = assemble_raw_prompt(ordered_vals)
            final_prompt = payload.final_prompt if payload.final_prompt else raw_prompt
            cur = conn.execute(
                """
                INSERT INTO scenes (project_id, title, selected_block_ids, raw_prompt, final_prompt, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    title,
                    json.dumps(block_ids),
                    raw_prompt,
                    final_prompt,
                    payload.status,
                    now,
                    now,
                ),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (cur.lastrowid,)).fetchone()
            return serialize_scene(row)

    @app.patch("/api/scenes/{scene_id}", dependencies=[Depends(require_auth)])
    def update_scene(scene_id: int, payload: SceneUpdate) -> dict[str, Any]:
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Scène introuvable.")
            title = payload.title.strip() if payload.title is not None else existing["title"]
            if not title:
                raise HTTPException(status_code=400, detail="Le titre de la scène ne peut pas être vide.")
            block_ids = (
                parse_block_ids(payload.selected_block_ids)
                if payload.selected_block_ids is not None
                else parse_block_ids(existing["selected_block_ids"])
            )
            if payload.raw_prompt is not None:
                raw_prompt = payload.raw_prompt
            elif payload.selected_block_ids is not None:
                _, ordered_vals = fetch_blocks_grouped_by_category(conn, block_ids)
                raw_prompt = assemble_raw_prompt(ordered_vals)
            else:
                raw_prompt = existing["raw_prompt"]

            final_prompt = payload.final_prompt if payload.final_prompt is not None else existing["final_prompt"]
            scene_status = payload.status if payload.status is not None else existing["status"]

            conn.execute(
                """
                UPDATE scenes
                SET title = ?, selected_block_ids = ?, raw_prompt = ?, final_prompt = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (title, json.dumps(block_ids), raw_prompt, final_prompt, scene_status, now, scene_id),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, existing["project_id"]))
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            return serialize_scene(row)

    @app.post(
        "/api/scenes/{scene_id}/duplicate",
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_auth)],
    )
    def duplicate_scene(scene_id: int) -> dict[str, Any]:
        now = utc_now_iso()
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Scène introuvable.")
            new_title = f"{existing['title']} (copie)"
            cur = conn.execute(
                """
                INSERT INTO scenes (project_id, title, selected_block_ids, raw_prompt, final_prompt, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'Brouillon', ?, ?)
                """,
                (
                    existing["project_id"],
                    new_title,
                    existing["selected_block_ids"],
                    existing["raw_prompt"],
                    existing["final_prompt"],
                    now,
                    now,
                ),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, existing["project_id"]))
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (cur.lastrowid,)).fetchone()
            return serialize_scene(row)

    @app.delete("/api/scenes/{scene_id}", dependencies=[Depends(require_auth)])
    def delete_scene(scene_id: int) -> dict[str, Any]:
        with db_session(cfg.db_path) as conn:
            existing = conn.execute("SELECT id, project_id FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Scène introuvable.")
            conn.execute("DELETE FROM scenes WHERE id = ?", (scene_id,))
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (utc_now_iso(), existing["project_id"]))
            return {"ok": True, "deleted_id": scene_id}

    # ---------- Ollama 2B Coherence ----------

    @app.get("/api/ai/status", dependencies=[Depends(require_auth)])
    async def ai_status() -> dict[str, Any]:
        if not cfg.ollama_base_url:
            return {"online": False, "model_available": False, "detail": "OLLAMA_BASE_URL non configuré"}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{cfg.ollama_base_url}/api/tags")
            if resp.status_code != 200:
                return {"online": False, "model_available": False, "detail": f"HTTP {resp.status_code}"}
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            target = cfg.ollama_model
            available = any(m == target or m.startswith(target) or target in m for m in models)
            return {
                "online": True,
                "model_available": available,
                "models_count": len(models),
            }
        except Exception as exc:
            return {"online": False, "model_available": False, "detail": str(exc)}

    @app.post("/api/ai/enhance", dependencies=[Depends(require_auth)])
    async def enhance_prompt(payload: EnhanceRequest) -> dict[str, Any]:
        if not cfg.ollama_base_url or not cfg.ollama_model:
            raise HTTPException(status_code=503, detail="Ollama n'est pas configuré dans .env.")

        grouped: dict[str, list[str]] = {}
        raw_prompt = payload.raw_prompt.strip()
        if payload.selected_block_ids:
            with db_session(cfg.db_path) as conn:
                grouped, ordered_vals = fetch_blocks_grouped_by_category(conn, parse_block_ids(payload.selected_block_ids))
            if not raw_prompt:
                raw_prompt = assemble_raw_prompt(ordered_vals)

        if not raw_prompt and not grouped:
            raise HTTPException(
                status_code=400,
                detail="Sélectionnez au moins une brique ou saisissez un texte avant d'appeler l'IA.",
            )

        system_prompt = get_system_prompt(payload.language)
        user_prompt = build_ollama_user_message(raw_prompt, grouped, payload.language)

        chat_body = {
            "model": cfg.ollama_model,
            "stream": False,
            "think": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {
                "temperature": 0.55,
                "top_p": 0.9,
                "repeat_penalty": 1.12,
                "num_predict": 320,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=cfg.ollama_timeout_seconds) as client:
                resp = await client.post(f"{cfg.ollama_base_url}/api/chat", json=chat_body)
                if resp.status_code == 400 and "think" in resp.text.lower():
                    # Retry for older Ollama/models that do not support the think flag
                    fallback_body = {k: v for k, v in chat_body.items() if k != "think"}
                    resp = await client.post(f"{cfg.ollama_base_url}/api/chat", json=fallback_body)
                if resp.status_code == 404:
                    # Fallback to /api/generate for older Ollama endpoints
                    gen_body = {
                        "model": cfg.ollama_model,
                        "system": system_prompt,
                        "prompt": user_prompt,
                        "stream": False,
                        "think": False,
                        "options": chat_body["options"],
                    }
                    resp = await client.post(f"{cfg.ollama_base_url}/api/generate", json=gen_body)
        except httpx.TimeoutException:
            raise HTTPException(
                status_code=504,
                detail=f"Délai dépassé lors de l'appel à Ollama ({int(cfg.ollama_timeout_seconds)}s). Le modèle 2B charge peut-être encore en mémoire.",
            )
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Impossible de joindre Ollama sur le réseau interne Docker ({exc.__class__.__name__}).",
            )

        if resp.status_code >= 400:
            err_text = resp.text[:400]
            raise HTTPException(
                status_code=502,
                detail=f"Erreur Ollama (HTTP {resp.status_code}) : {err_text}",
            )

        data = resp.json()
        raw_output = ""
        if isinstance(data.get("message"), dict):
            raw_output = data["message"].get("content", "")
        elif "response" in data:
            raw_output = data.get("response", "")

        final_prompt = clean_ai_output(raw_output)
        if not final_prompt:
            raise HTTPException(status_code=502, detail="Ollama a renvoyé une réponse vide.")

        updated_scene: Optional[dict[str, Any]] = None
        if payload.scene_id is not None:
            now = utc_now_iso()
            with db_session(cfg.db_path) as conn:
                scene = conn.execute("SELECT * FROM scenes WHERE id = ?", (payload.scene_id,)).fetchone()
                if scene:
                    next_status = "Généré" if scene["status"] == "Brouillon" else scene["status"]
                    conn.execute(
                        "UPDATE scenes SET final_prompt = ?, status = ?, updated_at = ? WHERE id = ?",
                        (final_prompt, next_status, now, payload.scene_id),
                    )
                    conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, scene["project_id"]))
                    row = conn.execute("SELECT * FROM scenes WHERE id = ?", (payload.scene_id,)).fetchone()
                    updated_scene = serialize_scene(row)

        return {
            "ok": True,
            "final_prompt": final_prompt,
            "language": payload.language,
            "scene": updated_scene,
        }

    # ---------- n8n Webhook Publishing ----------

    @app.post("/api/scenes/{scene_id}/publish", dependencies=[Depends(require_auth)])
    async def publish_scene_to_n8n(
        scene_id: int,
        override: Optional[PublishOverrideRequest] = None,
    ) -> dict[str, Any]:
        if not cfg.n8n_webhook_url:
            raise HTTPException(
                status_code=503,
                detail="N8N_WEBHOOK_URL n'est pas configuré dans le fichier .env côté serveur.",
            )

        with db_session(cfg.db_path) as conn:
            scene = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            if not scene:
                raise HTTPException(status_code=404, detail="Scène introuvable.")
            project = conn.execute("SELECT * FROM projects WHERE id = ?", (scene["project_id"],)).fetchone()
            if not project:
                raise HTTPException(status_code=404, detail="Projet associé introuvable.")

            # Persist any latest edits sent with the publish click before pushing to n8n
            title = (override.title.strip() if override and override.title is not None else scene["title"])
            block_ids = (
                parse_block_ids(override.selected_block_ids)
                if override and override.selected_block_ids is not None
                else parse_block_ids(scene["selected_block_ids"])
            )
            grouped_blocks, ordered_vals = fetch_blocks_grouped_by_category(conn, block_ids)
            raw_prompt = (
                override.raw_prompt
                if override and override.raw_prompt is not None
                else (scene["raw_prompt"] or assemble_raw_prompt(ordered_vals))
            )
            final_prompt = (
                override.final_prompt
                if override and override.final_prompt is not None
                else scene["final_prompt"]
            ).strip()

            if not final_prompt:
                raise HTTPException(
                    status_code=400,
                    detail="Le prompt final est vide. Assemblez ou générez un prompt avant d'envoyer vers n8n.",
                )

            now = utc_now_iso()
            conn.execute(
                """
                UPDATE scenes
                SET title = ?, selected_block_ids = ?, raw_prompt = ?, final_prompt = ?, updated_at = ?
                WHERE id = ?
                """,
                (title, json.dumps(block_ids), raw_prompt, final_prompt, now, scene_id),
            )

            webhook_payload = {
                "project_id": str(project["id"]),
                "project_name": project["name"],
                "scene_id": str(scene["id"]),
                "title": title,
                "final_prompt": final_prompt,
                "raw_blocks": grouped_blocks,
                "status": "Publié",
                "timestamp": now,
            }

        headers = {"Content-Type": "application/json"}
        if cfg.n8n_api_key:
            headers["X-API-Key"] = cfg.n8n_api_key

        try:
            async with httpx.AsyncClient(timeout=cfg.n8n_timeout_seconds) as client:
                resp = await client.post(cfg.n8n_webhook_url, json=webhook_payload, headers=headers)
        except httpx.TimeoutException:
            return JSONResponse(
                status_code=504,
                content={
                    "ok": False,
                    "detail": f"Délai dépassé lors de l'envoi vers n8n ({int(cfg.n8n_timeout_seconds)}s). Votre scène a été sauvegardée.",
                },
            )
        except httpx.RequestError as exc:
            return JSONResponse(
                status_code=502,
                content={
                    "ok": False,
                    "detail": f"Erreur réseau vers le webhook n8n ({exc.__class__.__name__}). Votre scène reste intacte.",
                },
            )

        if 200 <= resp.status_code < 300:
            published_at = utc_now_iso()
            with db_session(cfg.db_path) as conn:
                conn.execute(
                    "UPDATE scenes SET status = 'Publié', updated_at = ? WHERE id = ?",
                    (published_at, scene_id),
                )
                conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (published_at, project["id"]))
                updated_row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
            return {
                "ok": True,
                "status_code": resp.status_code,
                "scene": serialize_scene(updated_row),
                "webhook_response": resp.text[:500],
            }

        return JSONResponse(
            status_code=502,
            content={
                "ok": False,
                "status_code": resp.status_code,
                "detail": f"n8n a répondu HTTP {resp.status_code} : {resp.text[:400] or 'sans corps de réponse'}. Votre scène reste sauvegardée.",
            },
        )

    # ---------- Static Frontend & PWA ----------

    if FRONTEND_DIR.exists():
        app.mount("/css", StaticFiles(directory=FRONTEND_DIR / "css"), name="css")
        app.mount("/js", StaticFiles(directory=FRONTEND_DIR / "js"), name="js")
        app.mount("/icons", StaticFiles(directory=FRONTEND_DIR / "icons"), name="icons")

    @app.get("/manifest.json")
    def manifest() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/sw.js")
    def service_worker() -> FileResponse:
        return FileResponse(
            FRONTEND_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")

    return app


app = create_app()
