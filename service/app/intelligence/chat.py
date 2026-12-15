import asyncio
import re
import time

from app import schemas as s
from app.config import settings
from app.db import Session
from app.dependencies import require, resolve_run
from app.integrations import llm

from .tools import SKU, TOOLS, ReadTools


def local_choice(question, rows):
    lower = question.casefold()
    if any(
        word in lower for word in ("event", "festival", "holiday", "histor", "source")
    ):
        return "list_events", llm.Empty()
    sku = next(
        (
            k
            for k in rows
            if re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", question)
        ),
        None,
    )
    sku_like = re.search(r"\b[\w]+-[\w-]+\b", question)
    if (
        sku
        or sku_like
        or (
            len(rows) == 1
            and any(
                w in lower
                for w in ("available", "inventory", "stock level", "forecast")
            )
        )
    ):
        return (
            "get_inventory"
            if any(w in lower for w in ("inventory", "available", "stock level"))
            else "get_sku_forecast"
        ), SKU(sku=sku or (sku_like.group() if sku_like else next(iter(rows))))
    if any(w in lower for w in ("risk", "critical", "shortage")):
        return "list_risks", llm.Empty()
    return "get_run_summary", llm.Empty()


async def converse(context, question, tools):
    traces = []
    references = {}
    answers = []

    def execute(name, args):
        start = time.perf_counter()
        lines, refs, count = tools.execute(name, args)
        traces.append(
            s.Trace(
                tool=name,
                status="completed",
                duration_ms=int((time.perf_counter() - start) * 1000),
                result_count=count,
            )
        )
        answers.extend(lines)
        for ref in refs:
            references[(ref.recommendation_id, ref.event_id)] = ref
        return {"resultCount": count, "results": [line[:600] for line in lines[:8]]}

    if re.search(r"\b(what if|suppose|simulate)\b", question, re.IGNORECASE):
        answers.append(
            "Scenario changes are unavailable with mock analytics. These are the unchanged run results."
        )
        execute("list_risks", llm.Empty())
    elif settings.app_mode == "live":
        agent = llm.Agent(
            context,
            "Read persisted evidence to answer the question. Call the most relevant tools, then stop. Available SKUs: "
            + str(list(tools.rows)),
            question,
        )
        selection_started = time.perf_counter()
        try:
            async with asyncio.timeout(45):
                for i in range(4):
                    choice = await agent.choose(TOOLS, required=i == 0)
                    if not choice:
                        break
                    agent.respond(execute(*choice))
        except (llm.ProviderError, TimeoutError):
            traces.append(
                s.Trace(
                    tool="chat_selection",
                    status="partial",
                    duration_ms=int((time.perf_counter() - selection_started) * 1000),
                    result_count=0,
                )
            )
    if not any(t.status == "completed" for t in traces):
        execute(*local_choice(question, tools.rows))
    text = "\n".join(dict.fromkeys(answers)) or "No matching data in this run."
    return s.ChatResponse(
        answer=(
            "Synthetic simulation"
            if tools.source_mode == "fixture"
            else "Live commerce inputs"
        )
        + " - mock analytics\n"
        + text,
        source_mode=tools.source_mode,
        run_id=tools.run_id,
        evidence=list(references.values()),
        tool_calls=traces,
    )


async def answer(
    context: s.ClientContext, question: str, run_id: str | None = None, *, db=None
) -> s.ChatResponse:
    if db is None:
        with Session() as session:
            return await answer(context, question, run_id, db=session)
    run = require(resolve_run(context, db, run_id))
    return await converse(context, question, ReadTools.load(context, run, db))
