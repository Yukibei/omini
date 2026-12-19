from pathlib import Path
from statistics import mean
from time import monotonic
from uuid import UUID

import httpx
from pydantic import BaseModel, TypeAdapter

from client import submit


class Case(BaseModel):
    id: str
    sql: str
    high_risk: bool


class Observation(BaseModel):
    case_id: str
    run_id: UUID
    high_risk: bool
    predicted: str
    fingerprint: str
    duration_ms: int
    tools_ok: bool


class Evaluation(BaseModel):
    dataset: str
    rule_version: str
    skill_version: str
    parser_version: str
    profile: str
    positives: int
    negatives: int
    missed: list[str]
    false_alarms: list[str]
    miss_rate: float
    false_alarm_rate: float
    unknown: int
    valid_reports: int
    tools_ok: int
    mean_duration_ms: float
    observations: list[Observation]


def evaluate(client: httpx.Client) -> Evaluation:
    dataset = Path(__file__).parent / "fixtures/sql-v1.json"
    cases = TypeAdapter(list[Case]).validate_json(dataset.read_bytes())
    observations: list[Observation] = []
    versions: set[tuple[str, str, str, str]] = set()
    for case in cases:
        started = monotonic()
        run = submit(client, case.sql, "离线合成评测 sql-v1")
        report = run.report()
        versions.add((report.rule_version, report.skill_version, report.parser_version, report.model_profile))
        assert report.model_profile == "disabled" and report.model_status == "NOT_CONFIGURED"
        successes = {trace.name for trace in report.tool_trace if trace.status == "SUCCEEDED"}
        observations.append(Observation(
            case_id=case.id, run_id=run.runId, high_risk=case.high_risk, predicted=report.risk_level,
            fingerprint=report.template_fingerprint, duration_ms=round((monotonic()-started)*1000),
            tools_ok={"sql-risk-review", "tidb-parser", "sql-risk-rules"} <= successes,
        ))
        print(f"  {case.id:<22} {report.risk_level:<10} {observations[-1].duration_ms:>5} ms", flush=True)

    (rule, skill, parser, profile), = versions
    alarm = ("HIGH", "CRITICAL")
    missed = [r.case_id for r in observations if r.high_risk and r.predicted not in alarm]
    false_alarms = [r.case_id for r in observations if not r.high_risk and r.predicted in alarm]
    positives = sum(r.high_risk for r in observations)
    negatives = len(observations) - positives
    result = Evaluation(
        dataset=dataset.stem, rule_version=rule, skill_version=skill, parser_version=parser, profile=profile,
        positives=positives, negatives=negatives, missed=missed, false_alarms=false_alarms,
        miss_rate=len(missed)/positives, false_alarm_rate=len(false_alarms)/negatives,
        unknown=sum(r.predicted == "UNKNOWN" for r in observations), valid_reports=len(observations),
        tools_ok=sum(r.tools_ok for r in observations), mean_duration_ms=round(mean(r.duration_ms for r in observations), 1),
        observations=observations,
    )
    Path(f"logs/{result.dataset}-{rule}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(f"合成集 {len(cases)} 条 | 漏报 {len(missed)}/{positives} | 误报 {len(false_alarms)}/{negatives}"
          f" | 未知 {result.unknown} | 平均 {result.mean_duration_ms} ms")
    return result


def compare_reports() -> None:
    files = sorted(Path("logs").glob("sql-v1-rules_*.json"))
    if not files:
        print("本机尚无评测记录，可通过 evaluate 生成。")
        return
    for file in files:
        record = Evaluation.model_validate_json(file.read_bytes())
        print(f"  {record.rule_version}  漏报 {len(record.missed)}/{record.positives}   "
              f"误报 {len(record.false_alarms)}/{record.negatives}   未知 {record.unknown}   "
              f"平均 {record.mean_duration_ms} ms")
    print("  高危样本判为未知计入漏报。合成集用于回归，无法代表生产准确率。")
