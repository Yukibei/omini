import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph
from psycopg import AsyncConnection
from psycopg.conninfo import make_conninfo
from langchain_core.runnables import RunnableConfig

from ..contracts import ReviewReport, ReviewRequest
from .state import ReviewState


class AttemptConflict(Exception):
    pass


def database_conninfo() -> str:
    password = os.getenv("OMINI_DATABASE_PASSWORD", "")
    if not password:
        raise RuntimeError("OMINI_DATABASE_PASSWORD is required for LangGraph checkpoints")
    return make_conninfo(
        host=os.getenv("OMINI_DATABASE_HOST", "127.0.0.1"),
        port=int(os.getenv("OMINI_DATABASE_PORT", "55433")),
        dbname=os.getenv("OMINI_DATABASE_NAME", "omini"),
        user=os.getenv("OMINI_DATABASE_USER", "omini"),
        password=password,
    )


@asynccontextmanager
async def checkpoint_saver(conninfo: str) -> AsyncIterator[AsyncPostgresSaver]:
    async with AsyncPostgresSaver.from_conn_string(conninfo) as checkpointer:
        await checkpointer.setup()
        yield checkpointer


async def run_review(
    graph: CompiledStateGraph,
    request: ReviewRequest,
    conninfo: str,
) -> ReviewReport:
    thread_id = str(request.attempt_token)
    config: RunnableConfig = {
        "configurable": {"thread_id": thread_id},
        "metadata": {
            "run_id": str(request.run_id),
            "attempt_number": request.attempt_number,
            "trace_id": str(request.trace_id),
        },
    }
    async with await AsyncConnection.connect(conninfo, autocommit=True) as connection:
        await connection.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (thread_id,))
        try:
            snapshot = await graph.aget_state(config)
            if snapshot.values:
                saved_request_json = snapshot.values.get("request_json")
                if not isinstance(saved_request_json, str):
                    raise RuntimeError("Checkpoint has no request snapshot")
                if ReviewRequest.model_validate_json(saved_request_json) != request:
                    raise AttemptConflict
                saved_report_json = snapshot.values.get("report_json")
                if isinstance(saved_report_json, str):
                    return ReviewReport.model_validate_json(saved_report_json)
                if not snapshot.next:
                    raise RuntimeError("Checkpoint has no resumable graph node")
                state = await graph.ainvoke(None, config=config)
            else:
                initial_state: ReviewState = {
                    "request_json": request.model_dump_json(),
                    "tool_trace_json": "[]",
                }
                state = await graph.ainvoke(initial_state, config=config)
            report_json = state.get("report_json")
            if not isinstance(report_json, str):
                raise RuntimeError("LangGraph completed without a report")
            return ReviewReport.model_validate_json(report_json)
        finally:
            await connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (thread_id,))
