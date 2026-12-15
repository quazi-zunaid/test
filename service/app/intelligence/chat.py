from app.schemas import ChatResponse, ClientContext


async def answer(
    context: ClientContext, question: str, run_id: str | None = None
) -> ChatResponse:
    raise NotImplementedError("answer is outside Stage 0")
