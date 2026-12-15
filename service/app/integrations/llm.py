from openai import AsyncOpenAI

from app.schemas import ClientContext


async def get_llm_client(
    context: ClientContext,
) -> AsyncOpenAI:
    raise NotImplementedError("get_llm_client is outside Stage 0")
