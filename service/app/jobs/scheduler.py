from app.schemas import ClientContext


async def trigger_due_runs(
    context: ClientContext,
) -> list[str]:
    raise NotImplementedError("trigger_due_runs is outside Stage 0")
