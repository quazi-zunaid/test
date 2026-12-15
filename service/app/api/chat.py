from fastapi import APIRouter

from app import schemas as s
from app.dependencies import DB, Context, require, require_replay, resolve_run
from app.fixtures import fixture

router = APIRouter(prefix="/clients/{id}")


@router.post("/chat")
def chat(ctx: Context, db: DB, body: s.ChatRequest) -> s.ChatResponse:
    run = resolve_run(ctx, db, body.run_id)
    require_replay(ctx)
    response = s.ChatResponse.model_validate(fixture("chat"))
    require(run if run and run.id == response.run_id else None)
    return response
