from fastapi import APIRouter
from sqlalchemy import text

from app import schemas as s
from app.config import settings
from app.dependencies import DB

router = APIRouter()


@router.get("/health")
def health(db: DB) -> s.Health:
    db.execute(text("SELECT 1"))
    return s.Health(status="ok", database="ok", mode=settings.app_mode)
