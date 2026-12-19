from importlib.resources import files

from ..contracts import Identifier
from ..parser_bridge import ParserFailure


SKILL_VERSION = "sql-risk-review-v1"


def load_skill(version: Identifier) -> str:
    if version != SKILL_VERSION:
        raise ParserFailure("UNSUPPORTED_CONFIGURATION")
    return files("omini_review.agent").joinpath("sql-risk-review-v1.md").read_text(encoding="utf-8")
