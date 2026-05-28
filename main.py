"""
Family Chore Calendar - FastAPI Backend
A self-hosted fridge-calendar themed chore tracker for the whole family.
"""
import logging
import os
import sqlite3
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

# Ensure the app directory is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from accounts import authenticate, reset_account_password
from auth import (
    is_authenticated,
    login_session,
    logout_session,
    secret_key,
    session_display_name,
    session_is_admin,
    session_username,
    sync_session_account,
)
from database import init_db, seed_if_empty
from models import (
    list_people, create_people, update_people, delete_people,
    list_chores_for_month, get_chore, create_chore, update_chore, delete_chore,
    set_chore_complete, skip_chore_date, get_stats,
    validate_person_ids,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

APP_NAME = os.environ.get('CHORE_APP_NAME', 'Family Chore Calendar')
APP_VERSION = "1.4"  # bumping from 1.3.0; switching to simple major.minor format


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_if_empty()
    yield


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)

PUBLIC_PATHS = frozenset({'/login', '/api/auth/login', '/api/config', '/api/auth/forgot'})


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in PUBLIC_PATHS:
            return await call_next(request)
        if path in ('/static/styles.css', '/static/login.js'):
            return await call_next(request)
        if is_authenticated(request.session):
            return await call_next(request)
        if path.startswith('/api/'):
            return JSONResponse(status_code=401, content={'detail': 'Not authenticated'})
        return RedirectResponse(url='/login', status_code=303)


app.add_middleware(AuthMiddleware)
app.add_middleware(SessionMiddleware, secret_key=secret_key(), same_site='lax', https_only=True)


def require_admin(request: Request) -> None:
    account = sync_session_account(request.session)
    if not account or not account.get('is_admin'):
        raise HTTPException(status_code=403, detail='Admin access required')


# ---- Public Config ----

@app.get("/api/config")
def api_config():
    return {"app_name": APP_NAME, "version": APP_VERSION}


# ---- Pydantic Models ----

class PersonCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#FF6B6B", pattern=r"^#[0-9A-Fa-f]{6}$")
    emoji: str = Field(default="🧑", max_length=10)
    username: str = Field(..., min_length=2, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(..., min_length=4, max_length=200)

class PersonUpdate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#FF6B6B", pattern=r"^#[0-9A-Fa-f]{6}$")
    emoji: str = Field(default="🧑", max_length=10)


class ResetPasswordBody(BaseModel):
    password: str = Field(..., min_length=4, max_length=200)


class ChoreBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    person_ids: list[int] = Field(default_factory=list)
    recurrence: Optional[str] = Field(default=None, pattern=r"^(daily|weekly|monthly)?$")
    points: int = Field(default=1, ge=1, le=10)
    rotation_order: Optional[list[int]] = Field(default=None)

    @field_validator('start_date', 'end_date')
    @classmethod
    def validate_date(cls, v):
        try:
            datetime.strptime(v, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Invalid calendar date')
        return v

    @field_validator('end_date')
    @classmethod
    def end_after_start(cls, v, info):
        if 'start_date' in info.data and v < info.data['start_date']:
            raise ValueError('end_date must be on or after start_date')
        return v


ChoreCreate = ChoreBase
ChoreUpdate = ChoreBase


class CompleteBody(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    completed: Optional[bool] = None

    @field_validator('date')
    @classmethod
    def validate_date(cls, v):
        try:
            datetime.strptime(v, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Invalid calendar date')
        return v


class SkipBody(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    skipped: Optional[bool] = None

    @field_validator('date')
    @classmethod
    def validate_date(cls, v):
        try:
            datetime.strptime(v, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Invalid calendar date')
        return v


class LoginBody(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)


# ---- Auth ----

@app.get("/login")
def serve_login():
    static_dir = Path(__file__).parent / "static"
    login_path = static_dir / "login.html"
    if not login_path.exists():
        raise HTTPException(status_code=404, detail="Login page not found")
    return FileResponse(str(login_path))


@app.post("/api/auth/login")
def api_login(body: LoginBody, request: Request):
    account = authenticate(body.username, body.password)
    if account is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    login_session(request.session, account)
    return {
        "status": "ok",
        "username": account['username'],
        "display_name": account['display_name'],
        "is_admin": account['is_admin'],
    }


@app.post("/api/auth/logout")
def api_logout(request: Request):
    logout_session(request.session)
    return {"status": "logged_out"}


@app.post("/api/auth/forgot")
def api_forgot_password(body: LoginBody):
    username = body.username
    return {"status": "reset_instructions_sent", "message": "If the user exists, password reset instructions have been sent."}


@app.get("/api/auth/me")
def api_auth_me(request: Request):
    account = sync_session_account(request.session)
    return {
        "authenticated": is_authenticated(request.session),
        "username": account['username'] if account else session_username(request.session),
        "display_name": account['display_name'] if account else session_display_name(request.session),
        "is_admin": bool(account and account.get('is_admin')),
    }


# ---- Static File Serving ----

@app.get("/")
def serve_index():
    """Serve the SPA frontend."""
    static_dir = Path(__file__).parent / "static"
    index_path = static_dir / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(str(index_path))


@app.get("/static/{filename:path}")
def serve_static(filename: str):
    """Serve static files from the static directory."""
    static_dir = Path(__file__).parent / "static"
    file_path = (static_dir / filename).resolve()
    try:
        file_path.relative_to(static_dir.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Access denied")
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(file_path))


# ---- People API ----

@app.get("/api/people")
def api_list_people():
    return list_people()


@app.post("/api/people", status_code=201)
def api_create_people(person: PersonCreate, request: Request):
    require_admin(request)
    try:
        return create_people(
            person.name, person.color, person.emoji,
            person.username, person.password,
        )
    except sqlite3.IntegrityError as e:
        detail = str(e).lower()
        if 'accounts.username' in detail or 'username' in detail:
            raise HTTPException(status_code=409, detail="That username is already taken")
        raise HTTPException(status_code=409, detail="A person with that name already exists")
    except Exception as e:
        logger.error("Failed to create person: %s", e)
        raise HTTPException(status_code=400, detail="Could not save person")


@app.put("/api/people/{person_id}")
def api_update_people(person_id: int, person: PersonUpdate, request: Request):
    require_admin(request)
    try:
        result = update_people(person_id, person.name, person.color, person.emoji)
        if result is None:
            raise HTTPException(status_code=404, detail="Person not found")
        return result
    except HTTPException:
        raise
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="A person with that name already exists")
    except Exception as e:
        logger.error("Failed to update person: %s", e)
        raise HTTPException(status_code=400, detail="Could not save person")


@app.post("/api/people/{person_id}/reset-password")
def api_reset_person_password(person_id: int, body: ResetPasswordBody, request: Request):
    require_admin(request)
    if not reset_account_password(person_id, body.password):
        raise HTTPException(status_code=404, detail="Person account not found")
    return {"status": "password_reset"}


@app.delete("/api/people/{person_id}")
def api_delete_people(person_id: int, request: Request):
    require_admin(request)
    try:
        if not delete_people(person_id):
            raise HTTPException(status_code=404, detail="Person not found")
        return {"status": "deleted"}
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


# ---- Chores API ----

@app.get("/api/chores")
def api_list_chores(month: str = Query(None, pattern=r"^\d{4}-\d{2}$")):
    if month is None:
        month = datetime.now().strftime("%Y-%m")
    return list_chores_for_month(month)


@app.get("/api/chores/{chore_id}")
def api_get_chore(chore_id: int, month: str = Query(None, pattern=r"^\d{4}-\d{2}$")):
    result = get_chore(chore_id, month)
    if result is None:
        raise HTTPException(status_code=404, detail="Chore not found")
    return result


@app.post("/api/chores", status_code=201)
def api_create_chore(chore: ChoreCreate, request: Request):
    try:
        validate_person_ids(chore.person_ids)
        return create_chore(
            chore.title, chore.description,
            chore.start_date, chore.end_date,
            chore.recurrence, chore.person_ids,
            created_by=session_display_name(request.session),
            points=chore.points,
            rotation_order=chore.rotation_order,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Failed to create chore: %s", e)
        raise HTTPException(status_code=400, detail="Could not save chore")


@app.put("/api/chores/{chore_id}")
def api_update_chore(chore_id: int, chore: ChoreUpdate, request: Request):
    try:
        validate_person_ids(chore.person_ids)
        result = update_chore(
            chore_id, chore.title, chore.description,
            chore.start_date, chore.end_date,
            chore.recurrence, chore.person_ids,
            updated_by=session_display_name(request.session),
            points=chore.points,
            rotation_order=chore.rotation_order,
        )
        if result is None:
            raise HTTPException(status_code=404, detail="Chore not found")
        return result
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error("Failed to update chore: %s", e)
        raise HTTPException(status_code=400, detail="Could not update chore")


@app.delete("/api/chores/{chore_id}")
def api_delete_chore(chore_id: int):
    if not delete_chore(chore_id):
        raise HTTPException(status_code=404, detail="Chore not found")
    return {"status": "deleted"}


@app.patch("/api/chores/{chore_id}/complete")
def api_set_complete(
    chore_id: int,
    body: CompleteBody,
    month: str = Query(None, pattern=r"^\d{4}-\d{2}$"),
):
    try:
        result = set_chore_complete(chore_id, body.date, body.completed, month)
        if result is None:
            raise HTTPException(status_code=404, detail="Chore not found")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.patch("/api/chores/{chore_id}/skip")
def api_set_skip(
    chore_id: int,
    body: SkipBody,
    month: str = Query(None, pattern=r"^\d{4}-\d{2}$"),
):
    try:
        result = skip_chore_date(chore_id, body.date, body.skipped, month)
        if result is None:
            raise HTTPException(status_code=404, detail="Chore not found")
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/stats")
def api_stats(range: int = Query(default=30, ge=7, le=365)):
    return get_stats(range_days=range)


# ---- Main entry point ----
if __name__ == "__main__":
    import uvicorn
    print(f"🚀 {APP_NAME} starting on http://0.0.0.0:8080")
    uvicorn.run(app, host="0.0.0.0", port=8080)
