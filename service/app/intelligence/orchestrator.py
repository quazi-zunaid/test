from app.schemas import ClientContext, Run


async def run_analysis(context: ClientContext, run_id: str) -> Run:
    raise NotImplementedError("run_analysis is outside Stage 0")
