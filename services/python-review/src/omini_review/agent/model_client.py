import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import count
from time import monotonic
from typing import Literal, TypedDict, cast
from urllib.parse import urlparse

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from openai import ContentFilterFinishReasonError, LengthFinishReasonError
from pydantic import TypeAdapter, ValidationError

from ..contracts import Identifier, ModelAssessment, ModelEvidence, ReviewRequest, RuleEvaluation
from ..parser_bridge import ParserOutput


class ModelConfigurationError(Exception):
    pass


class ModelOutputError(Exception):
    def __init__(self, code: str, input_tokens: int | None = None, output_tokens: int | None = None):
        super().__init__(code)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class ModelRequestNotSent(Exception):
    pass


_IDENTIFIER = TypeAdapter(Identifier)
_REQUESTS = count(1)
_LIMIT = int(os.getenv("OMINI_LLM_REQUEST_LIMIT", "3"))
logger = logging.getLogger("omini.review")


class Thinking(TypedDict):
    type: Literal["disabled"]


class DeepSeekOptions(TypedDict):
    thinking: Thinking
    max_tokens: int


_JSON_GUIDE = """
用中文只输出一个 JSON 对象。结构示例（示例中的内容不是本次结论）
{"risk_level":"MEDIUM","summary":"结论与业务影响","findings":[{"statement_index":1,"severity":"MEDIUM","rationale":"引用该语句的具体字段或条件，解释影响"}],"uncertainties":["缺少的证据"],"recommendations":["人工核对步骤"]}
风险分级 LOW / MEDIUM / HIGH / CRITICAL，无证据时顶层用 UNKNOWN 且 findings 为空。
非 UNKNOWN 必须给出至少一条 finding。语句序号从 1 开始。两组说明均不得为空。
核对业务范围和谓词逻辑。问号代表隐藏的值，不能推断其内容。不得编造行数、索引、锁或执行计划。
只返回完整 JSON，禁止 Markdown 围栏及前后说明。每条分析用一句话，全文不超过 350 个汉字。
"""


class StructuredOutput(TypedDict):
    raw: AIMessage


@dataclass(frozen=True)
class ModelConfiguration:
    model_name: Identifier
    base_url: str
    api_key: str = field(repr=False)
    mode: Literal["deepseek", "json_mode", "json_schema"] = "json_schema"


def model_configuration(profile: str) -> ModelConfiguration | None:
    if profile == "disabled":
        return None
    if profile != "openai-compatible":
        raise ModelConfigurationError("MODEL_PROFILE_UNSUPPORTED")

    base_url = os.getenv("OMINI_LLM_BASE_URL", "").strip()
    api_key = os.getenv("OMINI_LLM_API_KEY", "").strip()
    model_name = os.getenv("OMINI_LLM_MODEL", "").strip()
    provided = (bool(base_url), bool(api_key), bool(model_name))
    if not any(provided):
        return None
    if not all(provided):
        raise ModelConfigurationError("MODEL_CONFIGURATION_INCOMPLETE")
    parsed_url = urlparse(base_url)
    if (parsed_url.scheme not in ("http", "https") or not parsed_url.netloc
            or parsed_url.username or parsed_url.password or parsed_url.query or parsed_url.fragment):
        raise ModelConfigurationError("MODEL_BASE_URL_INVALID")
    try:
        validated_model_name = _IDENTIFIER.validate_python(model_name)
    except ValidationError as error:
        raise ModelConfigurationError("MODEL_NAME_INVALID") from error
    mode = os.getenv("OMINI_LLM_MODE", "json_schema")
    if mode not in ("deepseek", "json_mode", "json_schema"):
        raise ModelConfigurationError("MODEL_MODE_INVALID")
    if parsed_url.scheme != "https" and parsed_url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ModelConfigurationError("MODEL_BASE_URL_INVALID")
    return ModelConfiguration(model_name=validated_model_name, base_url=base_url, api_key=api_key, mode=mode)


async def assess_sql(
    configuration: ModelConfiguration,
    request: ReviewRequest,
    skill_text: str,
    parsed: ParserOutput,
    rules: RuleEvaluation,
) -> tuple[ModelAssessment, int | None, int | None, int]:
    remaining = (request.deadline_at - datetime.now(timezone.utc)).total_seconds()
    timeout = min(90.0, remaining - 5.0)
    if timeout <= 0:
        raise ModelRequestNotSent("MODEL_DEADLINE_EXCEEDED")

    options: DeepSeekOptions | None = None
    if configuration.mode == "deepseek":
        options = DeepSeekOptions(thinking=Thinking(type="disabled"), max_tokens=1200)
    method: Literal["json_schema", "json_mode"] = (
        "json_schema" if configuration.mode == "json_schema" else "json_mode"
    )
    evidence = ModelEvidence(
        business_context=request.business_context,
        parser_version=parsed.parser_version,
        normalization_version=parsed.normalization_version,
        statements=parsed.statements,
        rule_findings=rules.findings,
        rule_risk_level=rules.risk_level,
    )
    started = monotonic()
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout) as client:
        model = ChatOpenAI(
            model=configuration.model_name, base_url=configuration.base_url,
            api_key=configuration.api_key, timeout=timeout, max_retries=0,
            http_async_client=client, http_socket_options=(), temperature=0, max_tokens=None if options else 2048,
            use_responses_api=False, extra_body=options,
        ).with_structured_output(ModelAssessment, method=method, include_raw=True)
        # 本地服务为单进程。每次进入模型节点（含 429 重试）均先占用一个请求名额。
        number = next(_REQUESTS)
        if number > _LIMIT:
            raise ModelRequestNotSent("MODEL_REQUEST_LIMIT")
        logger.info("model_dispatch run_id=%s request=%d limit=%d", request.run_id, number, _LIMIT)
        try:
            raw_response = await model.ainvoke([
                SystemMessage(content=skill_text + _JSON_GUIDE),
                HumanMessage(content=evidence.model_dump_json()),
            ])
        except (LengthFinishReasonError, ContentFilterFinishReasonError) as error:
            usage = error.completion.usage if error.completion else None
            reason = "MODEL_TRUNCATED" if isinstance(error, LengthFinishReasonError) else "MODEL_REFUSED"
            raise ModelOutputError(reason, usage.prompt_tokens if usage else None,
                                   usage.completion_tokens if usage else None) from None
        except ValidationError:
            raise ModelOutputError("MODEL_SCHEMA_INVALID") from None
    duration_ms = int((monotonic() - started) * 1000)
    if not isinstance(raw_response, dict):
        raise ModelOutputError("MODEL_STRUCTURED_OUTPUT_INVALID")
    raw = cast(StructuredOutput, raw_response).get("raw")
    if not isinstance(raw, AIMessage):
        raise ModelOutputError("MODEL_MESSAGE_INVALID")
    usage = raw.usage_metadata
    counts = (usage["input_tokens"], usage["output_tokens"]) if usage else (None, None)
    finish = raw.response_metadata.get("finish_reason")
    if raw.additional_kwargs.get("refusal") or finish == "content_filter":
        raise ModelOutputError("MODEL_REFUSED", *counts)
    if finish == "length":
        raise ModelOutputError("MODEL_TRUNCATED", *counts)
    if raw.tool_calls or raw.invalid_tool_calls or finish not in (None, "stop"):
        raise ModelOutputError("MODEL_FINISH_INVALID", *counts)
    if not isinstance(raw.content, str) or not raw.content.strip():
        raise ModelOutputError("MODEL_EMPTY_CONTENT", *counts)
    # 以完整返回文本为准，避免 SDK 部分解析、自动补全或缺失 parsed 元数据改变验收结果。
    try:
        assessment = ModelAssessment.model_validate_json(raw.content, strict=True)
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False)[0]
        field = next(iter(issue["loc"]), None)
        code = "MODEL_JSON_INVALID" if issue["type"] == "json_invalid" else "MODEL_SCHEMA_INVALID"
        if field in ModelAssessment.model_fields:
            code += "_" + str(field).upper()
        raise ModelOutputError(code, *counts) from None
    if (assessment.risk_level != "UNKNOWN") != bool(assessment.findings):
        raise ModelOutputError("MODEL_EVIDENCE_INVALID", *counts)
    if any(item.statement_index > len(parsed.statements) for item in assessment.findings):
        raise ModelOutputError("MODEL_STATEMENT_REFERENCE_INVALID", *counts)
    return assessment, *counts, duration_ms
