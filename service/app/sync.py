from datetime import datetime

from app.schemas import (
    ClientContext,
    SyncJob,
)


async def sync_client(
    context: ClientContext, start: datetime, end: datetime
) -> SyncJob:
    raise NotImplementedError("sync_client is outside Stage 0")
