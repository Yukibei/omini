import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from .contracts import Contract, FailureCode, Identifier, ReviewRequest, StatementEvidence


class ParserInput(Contract):
    sql_text: str


class ParserOutput(Contract):
    status: Literal["PARSED", "REJECTED"]
    error_code: Literal[
        "", "INVALID_REQUEST", "SQL_PARSE_ERROR", "STATEMENT_LIMIT", "PARSER_ERROR", "PARSER_OUTPUT_LIMIT"
    ]
    parser_version: Identifier
    normalization_version: Identifier
    statements: list[StatementEvidence] = Field(max_length=50)
    warning_count: Annotated[int, Field(strict=True, ge=0)]


class ParserFailure(Exception):
    def __init__(self, code: FailureCode) -> None:
        self.code = code
        super().__init__(code)


def parse(request: ReviewRequest) -> ParserOutput:
    root = Path(__file__).resolve().parents[4]
    suffix = ".exe" if os.name == "nt" else ""
    executable = root / "services" / "tidb-parser" / "bin" / f"tidb-parser{suffix}"
    remaining = (request.deadline_at - datetime.now(timezone.utc)).total_seconds()
    if remaining <= 0:
        raise ParserFailure("DEADLINE_EXCEEDED")
    if not executable.is_file():
        raise ParserFailure("PARSER_NOT_READY")
    try:
        # 受控 CLI 将 stdout 限制在 1 MiB；禁止 shell，原 SQL 仅通过 stdin 传递。
        result = subprocess.run(
            [str(executable)], input=ParserInput(sql_text=request.sql_text).model_dump_json().encode(),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=min(5.0, remaining), check=False,
        )
    except subprocess.TimeoutExpired:
        raise ParserFailure("DEADLINE_EXCEEDED") from None
    except OSError:
        raise ParserFailure("PARSER_ERROR") from None
    if result.returncode != 0 or len(result.stdout) > 1024 * 1024 + 1:
        raise ParserFailure("PARSER_ERROR")
    try:
        output = ParserOutput.model_validate_json(result.stdout)
    except ValidationError:
        raise ParserFailure("PARSER_ERROR") from None
    if output.status == "REJECTED":
        code = output.error_code
        if code not in ("SQL_PARSE_ERROR", "STATEMENT_LIMIT", "PARSER_OUTPUT_LIMIT", "PARSER_ERROR"):
            raise ParserFailure("PARSER_ERROR")
        raise ParserFailure(code)
    if output.error_code or not output.statements:
        raise ParserFailure("PARSER_ERROR")
    if [statement.index for statement in output.statements] != list(range(1, len(output.statements) + 1)):
        raise ParserFailure("PARSER_ERROR")
    return output
