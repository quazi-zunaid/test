from app import models as m
from app import schemas as s
from app.dependencies import DB, Context, fail, require_replay, resolve_run
from app.intelligence.chat import answer
from fastapi import APIRouter

router = APIRouter(prefix="/clients/{id}")


@router.post("/chat")
async def chat(ctx: Context, db: DB, body: s.ChatRequest) -> s.ChatResponse:
    run = resolve_run(ctx, db, body.run_id)
    if ctx.adapter_type != "kibo" or not db.get(m.Integration, ctx.id).config_revision:
        require_replay(ctx)
    if not run or run.status not in {"completed", "partial"}:
        fail(400, "NO_RESULTS", "Complete an analysis before asking about this run.")
    if (run.analysis or {}).get("calculationMode") != "computed" and not (
        ctx.id == "demo-commerce"
        and db.get(m.Integration, ctx.id).config.get("_replay")
    ):
        fail(
            400,
            "NO_RESULTS",
            "Run a computed analysis before asking for recommendations.",
        )
    return await answer(ctx, body.question, run.id, db=db)
