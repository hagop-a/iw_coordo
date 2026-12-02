from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from redis import Redis
from sqlalchemy import text

from app.api import assistant
from app.core.config import get_settings
from app.core.db import get_engine

app = FastAPI(title="Coordo API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(assistant.router)


def _check_database() -> bool:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _check_redis() -> bool:
    try:
        return bool(Redis.from_url(get_settings().redis_url, socket_timeout=2).ping())
    except Exception:
        return False


@app.get("/health")
def health(response: Response) -> dict[str, str]:
    checks = {"database": _check_database(), "redis": _check_redis()}
    if not all(checks.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if all(checks.values()) else "degraded",
        **{name: "ok" if passed else "unavailable" for name, passed in checks.items()},
    }
