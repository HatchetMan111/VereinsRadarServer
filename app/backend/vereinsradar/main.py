"""FastAPI-Anwendung für VereinsRadar."""
from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, db, portal, service, zufi

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("vereinsradar")

WATCH_WORKER_INTERVAL_SECONDS = 180


async def _watchlist_worker() -> None:
    await asyncio.sleep(15)
    while True:
        try:
            processed = await asyncio.to_thread(service.process_watchlist_due)
            if processed:
                logger.info("Watchlist-Prüfung: %s", processed)
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - defensiver Worker
            logger.exception("Watchlist-Worker fehlgeschlagen")
        await asyncio.sleep(WATCH_WORKER_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = asyncio.create_task(_watchlist_worker())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="VereinsRadar", version=config.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return response


# ── Auth-Helfer ─────────────────────────────────────────────────────────────

def require_auth(request: Request) -> None:
    token = request.cookies.get(config.COOKIE_NAME)
    if not auth.session_valid(token):
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "Bitte anmelden."})


def _set_session_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(
        config.COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=config.COOKIE_SECURE,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(config.COOKIE_NAME, path="/")


def _error(code: str, message: str, status: int, extra: dict[str, Any] | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if extra:
        detail.update(extra)
    return HTTPException(status_code=status, detail=detail)


# ── Pydantic-Modelle ────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    password: str = ""


class SetupRequest(BaseModel):
    password: str = ""


class PasswordChangeRequest(BaseModel):
    current_password: str = ""
    new_password: str = ""


class SearchRequest(BaseModel):
    q: str = ""
    mode: str = "all"
    similar: bool = False
    include_deleted: bool = False
    state: str = ""
    court: str = ""
    register_number: str = ""
    city: str = ""
    page_size: int = 100
    refresh: bool = False


class NotesRequest(BaseModel):
    note: str = ""
    tags: list[str] = []


class DetailsRequest(BaseModel):
    refresh: bool = False


class WatchRequest(BaseModel):
    verein_id: int


class SettingsRequest(BaseModel):
    quota_per_hour: Optional[int] = None
    cache_ttl_hours: Optional[int] = None
    watch_interval_hours: Optional[int] = None


# ── Öffentliche Endpunkte ───────────────────────────────────────────────────

@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "version": config.VERSION, "time": db.utcnow()}


@app.get("/api/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    return {
        "setup_required": auth.setup_required(),
        "authenticated": auth.session_valid(request.cookies.get(config.COOKIE_NAME)),
    }


@app.post("/api/auth/setup")
def auth_setup(payload: SetupRequest, response: Response) -> dict[str, Any]:
    if not auth.setup_required():
        raise _error("already_setup", "Die Erstinstallation ist bereits abgeschlossen.", 400)
    try:
        auth.set_password(payload.password)
    except ValueError as exc:
        raise _error("weak_password", str(exc), 400)
    token, max_age = auth.create_session()
    _set_session_cookie(response, token, max_age)
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    if auth.setup_required():
        raise _error("setup_required", "Bitte zuerst ein Admin-Passwort festlegen.", 400)
    if not auth.check_password(payload.password):
        raise _error("bad_credentials", "Falsches Passwort.", 401)
    token, max_age = auth.create_session()
    _set_session_cookie(response, token, max_age)
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict[str, Any]:
    auth.delete_session(request.cookies.get(config.COOKIE_NAME))
    _clear_session_cookie(response)
    return {"ok": True}


# ── Geschützte API ──────────────────────────────────────────────────────────

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/auth/me")
def auth_me() -> dict[str, Any]:
    return {"authenticated": True}


@router.post("/auth/password")
def auth_change_password(payload: PasswordChangeRequest, request: Request, response: Response) -> dict[str, Any]:
    if not auth.check_password(payload.current_password):
        raise _error("bad_credentials", "Das aktuelle Passwort ist falsch.", 400)
    try:
        auth.set_password(payload.new_password)
    except ValueError as exc:
        raise _error("weak_password", str(exc), 400)
    auth.delete_all_sessions()
    token, max_age = auth.create_session()
    _set_session_cookie(response, token, max_age)
    return {"ok": True}


@router.get("/meta")
def meta() -> dict[str, Any]:
    return {
        "version": config.VERSION,
        "states": portal.STATES,
        "courts": portal.COURTS,
        "modes": [
            {"value": "all", "label": "Alle Schlagwörter"},
            {"value": "min", "label": "Mindestens ein Schlagwort"},
            {"value": "exact", "label": "Exakter Vereinsname"},
        ],
        "page_sizes": portal.PAGE_SIZES,
        "quota": service.quota_status(),
        "settings": service.get_settings(),
        "change_field_labels": service.CHANGE_FIELD_LABELS,
        "portal_search_url": portal.PORTAL_SEARCH_URL,
        "portal_base": config.PORTAL_BASE,
        "zufi_base": config.ZUFI_BASE,
        "result_limit": 100,
    }


@router.post("/search")
def search(payload: SearchRequest) -> dict[str, Any]:
    try:
        return service.perform_search(payload.model_dump(), refresh=payload.refresh)
    except service.SearchValidationError as exc:
        raise _error("validation", str(exc), 400)
    except service.QuotaExceeded as exc:
        raise _error("quota_exceeded", str(exc), 429, {"quota": exc.quota})
    except portal.PortalFormatError as exc:
        raise _error("portal_format", str(exc), 502)
    except portal.PortalUnavailableError as exc:
        raise _error("portal_unavailable", str(exc), 502)
    except portal.PortalError as exc:
        raise _error("portal_error", str(exc), 502)


@router.get("/vereine")
def vereine_list(q: str = "", limit: int = Query(200, ge=1, le=500)) -> dict[str, Any]:
    return {"items": service.list_vereine(q, limit)}


@router.get("/vereine/{verein_id}")
def verein_detail(verein_id: int) -> dict[str, Any]:
    data = service.get_verein(verein_id)
    if data is None:
        raise _error("not_found", "Verein nicht gefunden.", 404)
    return data


@router.patch("/vereine/{verein_id}/notes")
def verein_notes(verein_id: int, payload: NotesRequest) -> dict[str, Any]:
    data = service.update_notes(verein_id, payload.note, payload.tags)
    if data is None:
        raise _error("not_found", "Verein nicht gefunden.", 404)
    return data


@router.post("/vereine/{verein_id}/details")
def verein_details(verein_id: int, payload: DetailsRequest) -> dict[str, Any]:
    try:
        return service.fetch_verein_details(verein_id, refresh=payload.refresh)
    except LookupError as exc:
        raise _error("not_found", str(exc), 404)
    except service.SearchValidationError as exc:
        raise _error("validation", str(exc), 400)
    except service.QuotaExceeded as exc:
        raise _error("quota_exceeded", str(exc), 429, {"quota": exc.quota})
    except portal.PortalFormatError as exc:
        raise _error("portal_format", str(exc), 502)
    except portal.PortalUnavailableError as exc:
        raise _error("portal_unavailable", str(exc), 502)
    except portal.PortalError as exc:
        raise _error("portal_error", str(exc), 502)


@router.get("/watchlist")
def watchlist_list() -> dict[str, Any]:
    return {"items": service.list_watchlist()}


@router.post("/watchlist")
def watchlist_add(payload: WatchRequest) -> dict[str, Any]:
    try:
        item = service.add_watchlist(payload.verein_id)
    except LookupError as exc:
        raise _error("not_found", str(exc), 404)
    return {"ok": True, "item": item}


@router.delete("/watchlist/{verein_id}")
def watchlist_remove(verein_id: int) -> dict[str, Any]:
    return {"removed": service.remove_watchlist(verein_id)}


@router.post("/watchlist/{verein_id}/check")
def watchlist_check(verein_id: int) -> dict[str, Any]:
    try:
        return service.check_watchlist_verein(verein_id)
    except LookupError as exc:
        raise _error("not_found", str(exc), 404)
    except service.QuotaExceeded as exc:
        raise _error("quota_exceeded", str(exc), 429, {"quota": exc.quota})
    except portal.PortalFormatError as exc:
        raise _error("portal_format", str(exc), 502)
    except portal.PortalUnavailableError as exc:
        raise _error("portal_unavailable", str(exc), 502)
    except portal.PortalError as exc:
        raise _error("portal_error", str(exc), 502)


@router.get("/changes")
def changes_list(limit: int = Query(100, ge=1, le=500), open_only: bool = False) -> dict[str, Any]:
    return {"items": service.list_changes(limit=limit, unacknowledged_only=open_only)}


@router.post("/changes/ack-all")
def changes_ack_all() -> dict[str, Any]:
    return {"updated": service.acknowledge_all_changes()}


@router.post("/changes/{change_id}/ack")
def changes_ack(change_id: int) -> dict[str, Any]:
    if not service.acknowledge_change(change_id):
        raise _error("not_found", "Änderung nicht gefunden.", 404)
    return {"ok": True}


@router.get("/stats/overview")
def stats_overview(days: int = Query(30, ge=1, le=3650)) -> dict[str, Any]:
    return service.stats_overview(days)


@router.get("/stats/breakdown")
def stats_breakdown(dimension: str = "state") -> dict[str, Any]:
    try:
        return service.stats_breakdown(dimension)
    except service.SearchValidationError as exc:
        raise _error("validation", str(exc), 400)


@router.get("/stats/timeseries")
def stats_timeseries(days: int = Query(30, ge=1, le=365)) -> dict[str, Any]:
    return service.stats_timeseries(days)


@router.get("/stats/dashboard")
def stats_dashboard(days: int = Query(30, ge=1, le=3650)) -> dict[str, Any]:
    return service.stats_dashboard(days)


@router.get("/history")
def history(limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
    return {"items": service.search_history(limit)}


@router.get("/export")
def export(kind: str = Query("vereine"), fmt: str = Query("csv")) -> Response:
    try:
        filename, media_type, items = service.export_data(kind, fmt)
    except service.SearchValidationError as exc:
        raise _error("validation", str(exc), 400)
    if fmt == "csv":
        content = service.items_to_csv(items)
    else:
        content = json.dumps(
            {"exported_at": db.utcnow(), "type": kind, "count": len(items), "items": items},
            ensure_ascii=False,
            indent=2,
        )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/settings")
def settings_get() -> dict[str, Any]:
    return service.get_settings()


@router.patch("/settings")
def settings_patch(payload: SettingsRequest) -> dict[str, Any]:
    try:
        return service.update_settings(payload.model_dump(exclude_none=True))
    except service.SearchValidationError as exc:
        raise _error("validation", str(exc), 400)


@router.post("/demo/seed")
def demo_seed() -> dict[str, Any]:
    return service.seed_demo()


@router.post("/demo/clear")
def demo_clear() -> dict[str, Any]:
    return service.clear_demo()


@router.get("/system/status")
def system_status() -> dict[str, Any]:
    return service.system_status()


@router.get("/zufi/court")
def zufi_court(plz: str = Query(...), ags: str = "") -> dict[str, Any]:
    try:
        return zufi.find_court(plz, ags)
    except zufi.ZufiError as exc:
        raise _error("zufi_error", str(exc), 502)


@router.get("/zufi/services")
def zufi_services(query: str = Query("Vereinsregister"), limit: int = Query(8, ge=1, le=20)) -> dict[str, Any]:
    try:
        return {"items": zufi.search_services(query, limit)}
    except zufi.ZufiError as exc:
        raise _error("zufi_error", str(exc), 502)


app.include_router(router)


# ── Frontend (statisch) + SPA-Fallback ──────────────────────────────────────

if config.FRONTEND_DIST.is_dir() and (config.FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(config.FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path == "api":
        return JSONResponse({"detail": {"code": "not_found", "message": "Nicht gefunden."}}, status_code=404)
    dist = config.FRONTEND_DIST
    try:
        dist_resolved = dist.resolve()
    except OSError:
        dist_resolved = dist
    if full_path:
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist_resolved)
            if candidate.is_file():
                return FileResponse(candidate)
        except ValueError:
            pass
    index = dist / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(
        {"detail": {"code": "frontend_missing", "message": "Frontend ist noch nicht gebaut."}},
        status_code=404,
    )
