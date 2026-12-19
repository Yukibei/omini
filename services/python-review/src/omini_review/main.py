import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from .contracts import HealthResponse, InputError, ReviewRejected, ReviewReport, ReviewRequest
from .agent.graph import build_review_graph
from .agent.storage import AttemptConflict, checkpoint_saver, database_conninfo, run_review
from .logging_config import close_logging, configure_logging
from .parser_bridge import ParserFailure
from .resources.events import Replay
from .resources.forecast import CapacityReport, forecast


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    try:
        conninfo = database_conninfo()
        async with checkpoint_saver(conninfo) as checkpointer:
            app.state.review_graph = build_review_graph(checkpointer)
            app.state.database_conninfo = conninfo
            yield
    finally:
        close_logging()


logger = logging.getLogger("omini.review")
app = FastAPI(title="omini Python Review", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8080", "http://localhost:8080"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exception: RequestValidationError) -> Response:
    # 默认校验错误会回显输入；评审请求可能包含完整 SQL。
    for error in exception.errors()[:20]:
        location = error.get("loc", ())
        field = location[1] if len(location) > 1 else "body"
        safe_field = field if field in ReviewRequest.model_fields else "body_or_unknown_field"
        logger.warning("invalid_request field=%s type=%s", safe_field, error["type"])
    return Response(content=InputError().model_dump_json(), status_code=422, media_type="application/json")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(checked_at=datetime.now(timezone.utc))


@app.post("/v1/resources/forecast", response_model=CapacityReport)
def resource_forecast(data: Replay) -> CapacityReport | Response:
    try:
        report = forecast(data)
    except ValueError as error:
        return Response(InputError(message=str(error)).model_dump_json(), status_code=422,
                        media_type="application/json")
    logger.info("forecast_completed as_of=%s points=%d", report.as_of, len(report.backtest.points))
    return report


@app.post("/v1/review", response_model=ReviewReport)
async def review(request: ReviewRequest, http_request: Request) -> ReviewReport | Response:
    try:
        graph = http_request.app.state.review_graph
        conninfo = http_request.app.state.database_conninfo
        report = await run_review(graph, request, conninfo)
    except ParserFailure as failure:
        logger.info("review_rejected run_id=%s code=%s", request.run_id, failure.code)
        rejection = ReviewRejected(
            run_id=request.run_id, revision_id=request.revision_id, trace_id=request.trace_id,
            attempt_number=request.attempt_number, attempt_token=request.attempt_token,
            error_code=failure.code,
        )
        status = 501 if failure.code == "PARSER_NOT_READY" else 408 if failure.code == "DEADLINE_EXCEEDED" else 400
        return Response(rejection.model_dump_json(), status_code=status, media_type="application/json")
    except AttemptConflict:
        rejection = ReviewRejected(
            run_id=request.run_id, revision_id=request.revision_id, trace_id=request.trace_id,
            attempt_number=request.attempt_number, attempt_token=request.attempt_token,
            error_code="ATTEMPT_CONFLICT",
        )
        return Response(rejection.model_dump_json(), status_code=409, media_type="application/json")
    except Exception as error:
        logger.error("review_runtime_failed run_id=%s error_type=%s", request.run_id, type(error).__name__)
        return Response(status_code=503)
    logger.info(
        "review_completed run_id=%s mode=%s model_status=%s",
        request.run_id, report.analysis_mode, report.model_status,
    )
    return report
