import asyncio
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from omini_review.agent.graph import build_review_graph
from omini_review.agent.skill import SKILL_VERSION
from omini_review.agent.state import ReviewState
from omini_review.contracts import ModelAssessment, ModelFinding, ReviewReport, ReviewRequest
from omini_review.review import RULE_VERSION


class Format(BaseModel):
    type: str


class Message(BaseModel):
    role: str
    content: str


class Payload(BaseModel):
    response_format: Format
    messages: list[Message]
    thinking: Format | None = None
    max_tokens: int | None = None


class Choice(BaseModel):
    index: int = 0
    message: Message
    finish_reason: str = "stop"


class Usage(BaseModel):
    prompt_tokens: int = 55
    completion_tokens: int = 23
    total_tokens: int = 78


class Completion(BaseModel):
    id: str = "offline"
    model: str = "contract-test"
    object: str = "chat.completion"
    created: int = 0
    choices: list[Choice]
    usage: Usage = Usage()


def sample() -> ReviewRequest:
    return ReviewRequest(
        run_id=uuid4(), ticket_id=uuid4(), revision_id=uuid4(), trace_id=uuid4(),
        attempt_number=1, attempt_token=uuid4(), business_id="demo", dialect="tidb",
        target_environment="isolated", sql_text="UPDATE orders SET status='omit_this_literal'",
        business_context="离线测试", rule_version=RULE_VERSION, skill_version=SKILL_VERSION,
        model_profile="openai-compatible", deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
    )


async def verify() -> None:
    graph = build_review_graph(InMemorySaver())
    assessment = ModelAssessment(
        risk_level="LOW", summary="仅用于验证规则不可被覆盖",
        findings=[ModelFinding(statement_index=1, severity="LOW", rationale="测试意见")],
        uncertainties=["未知行数"], recommendations=["人工复核"],
    )
    valid = assessment.model_dump_json()
    cases = [
        ("deepseek", [429, valid], "SUCCEEDED"),
        ("json_schema", [valid], "SUCCEEDED"),
        ("json_mode", ["{}"], "INVALID_OUTPUT"),
        ("json_mode", [""], "INVALID_OUTPUT"),
        ("json_mode", [valid[:-1]], "INVALID_OUTPUT"),
        ("json_mode", ["length"], "INVALID_OUTPUT"),
        ("deepseek", [valid.replace('"statement_index":1', '"statement_index":2')], "INVALID_OUTPUT"),
        ("deepseek", [401], "FAILED"),
        ("deepseek", [503], "OUTCOME_UNKNOWN"),
        ("deepseek", ["timeout"], "OUTCOME_UNKNOWN"),
        ("deepseek", [], "FAILED"),
    ]
    for mode, responses, expected in cases:
        os.environ["OMINI_LLM_MODE"] = mode
        pending = list(responses)
        calls: list[Payload] = []

        async def simulate(client: httpx.AsyncClient, request: httpx.Request) -> httpx.Response:
            body = Payload.model_validate_json(request.content)
            calls.append(body)
            reply = pending.pop(0)
            if reply == "timeout":
                raise httpx.ReadTimeout("offline", request=request)
            if isinstance(reply, int):
                return httpx.Response(reply, request=request, content=b'{"error":{"message":"offline"}}')
            finish = "length" if reply == "length" else "stop"
            result = Completion(choices=[Choice(message=Message(role="assistant", content=reply), finish_reason=finish)])
            return httpx.Response(200, request=request, content=result.model_dump_json().encode(),
                                  headers={"content-type": "application/json"})

        req = sample()
        config = RunnableConfig(configurable={"thread_id": str(req.attempt_token)})
        state = ReviewState(request_json=req.model_dump_json(), tool_trace_json="[]")
        with patch.object(httpx.AsyncClient, "_send_single_request", simulate):
            result = await graph.ainvoke(state, config=config)
        report = ReviewReport.model_validate_json(result["report_json"])
        trace = report.tool_trace[-1]
        print(f"离线协议  {mode}  {report.model_status}  {trace.error_code or 'OK'}  模拟请求 {len(calls)}")
        assert not pending and len(calls) == len(responses)
        assert report.model_status == expected and report.risk_level == "HIGH"
        assert report.degraded == (expected != "SUCCEEDED")
        if responses == [503]:
            assert trace.error_code == "MODEL_HTTP_503"
        if responses == ["timeout"]:
            assert trace.error_code == "MODEL_TIMEOUT"
        if not responses:
            assert trace.error_code == "MODEL_REQUEST_LIMIT"
        if responses == ["length"]:
            assert trace.error_code == "MODEL_TRUNCATED"
        if responses == [""]:
            assert trace.error_code == "MODEL_EMPTY_CONTENT"
        if responses == [valid[:-1]]:
            assert trace.error_code == "MODEL_JSON_INVALID"
        if expected in ("SUCCEEDED", "INVALID_OUTPUT"):
            assert (trace.input_tokens, trace.output_tokens) == (55, 23)
        for payload in calls:
            assert "omit_this_literal" not in payload.messages[-1].content
            assert payload.response_format.type == ("json_schema" if mode == "json_schema" else "json_object")
            if mode == "deepseek":
                assert payload.thinking.type == "disabled" and payload.max_tokens == 1200


if __name__ == "__main__":
    asyncio.run(verify())
