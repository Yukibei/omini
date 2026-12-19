from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
from pydantic import TypeAdapter

from client import Failure, Label, Opinion, Revise, Run, Start, Summary, post, submit
from omini_review.contracts import ReviewRejected, ReviewReport, ReviewRequest
from omini_review.resources.events import Campaign, Demand, Price, Replay
from omini_review.resources.forecast import CapacityReport
from omini_review.review import RULE_VERSION


def verify_feedback(client: httpx.Client) -> None:
    run = submit(client, "UPDATE demo_shop SET state=2 WHERE shop_id=4", "人工复核合成样本")
    report = run.report()
    assert report.risk_level == "UNKNOWN"
    run_path = f"/review-tickets/{run.ticketId}/runs"
    key = str(uuid4())
    local = Start(revisionId=run.revisionId, useModel=False)
    original = post(client, run_path, local, key).raise_for_status()
    duplicate = post(client, run_path, local, key).raise_for_status()
    assert Run.model_validate_json(original.content).runId == Run.model_validate_json(duplicate.content).runId
    conflict = post(client, run_path, Start(revisionId=run.revisionId, useModel=True), key)
    assert conflict.status_code == 409 and Failure.model_validate_json(conflict.content).code == "IDEMPOTENCY_CONFLICT"
    path = f"/review-runs/{run.runId}/labels"
    key = str(uuid4())
    first = Opinion(riskLevel="MEDIUM", reason="合成标注：门店维度可能包含多个订单。")
    second = Opinion(riskLevel="HIGH", reason="合成复核：按批量变更处理。")
    saved = Label.model_validate_json(post(client, path, first, key).raise_for_status().content)
    assert saved.reason == first.reason
    assert Label.model_validate_json(post(client, path, first, key).raise_for_status().content) == saved
    conflict = post(client, path, second, key)
    assert conflict.status_code == 409 and Failure.model_validate_json(conflict.content).code == "IDEMPOTENCY_CONFLICT"
    latest = Label.model_validate_json(post(client, path, second).raise_for_status().content)
    labels = TypeAdapter(list[Label]).validate_json(client.get(path).raise_for_status().content)
    assert labels == [latest, saved]
    original = client.get(f"/review-runs/{run.runId}").raise_for_status()
    assert Run.model_validate_json(original.content).report() == report
    templates = TypeAdapter(list[Summary]).validate_json(client.get("/review-templates?limit=100").raise_for_status().content)
    assert any(t.fingerprint == report.template_fingerprint and t.ruleVersion == report.rule_version
               and t.reviewed >= 1 and t.disagreements == t.reviewed for t in templates)
    revision = Revise(sqlText="SELECT 1", businessContext="合成新版本", expectedRevisionId=run.revisionId)
    post(client, f"/review-tickets/{run.ticketId}/revisions", revision).raise_for_status()
    stale = post(client, path, second)
    assert stale.status_code == 409 and Failure.model_validate_json(stale.content).code == "STALE_REVISION"
    assert Label.model_validate_json(post(client, path, first, key).raise_for_status().content) == saved
    print(f"复核通过 | 原始报告不变、意见历史、幂等冲突、旧版本保护、模板统计 | {run.runId}")


def verify_snapshot(client: httpx.Client) -> None:
    body = ReviewRequest(run_id=uuid4(), ticket_id=uuid4(), revision_id=uuid4(), trace_id=uuid4(),
                         attempt_number=1, attempt_token=uuid4(), business_id="demo", dialect="tidb",
                         target_environment="isolated", sql_text="SELECT 1", business_context="checkpoint",
                         rule_version=RULE_VERSION, skill_version="sql-risk-review-v1", model_profile="disabled",
                         deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30))
    first = ReviewReport.model_validate_json(post(client, "/review", body).raise_for_status().content)
    replay = ReviewReport.model_validate_json(post(client, "/review", body).raise_for_status().content)
    assert first == replay
    conflict = post(client, "/review", body.model_copy(update={"sql_text": "SELECT 2"}))
    assert conflict.status_code == 409 and ReviewRejected.model_validate_json(conflict.content).error_code == "ATTEMPT_CONFLICT"
    print("检查点通过 | 完成快照重放、请求冲突拒绝")


def calculate(client: httpx.Client, data: Replay) -> CapacityReport:
    response = post(client, "/resources/forecast", data).raise_for_status()
    return CapacityReport.model_validate_json(response.content)


def verify_capacity(client: httpx.Client, data: Replay, report: CapacityReport) -> None:
    assert (report.duplicates, report.similar, report.excluded, report.pending) == (1, 1, 1, 1)
    assert report.current_nodes == 100 and report.prediction.predicted_load == 129
    assert (report.required_nodes, report.reserve_nodes, report.shortage) == (149, 20, 49)
    assert report.budget_gap_cents == 19000 and report.affordable_nodes == 130
    assert len(report.backtest.points) == 11 and report.backtest.skipped_days == 0
    assert calculate(client, data.model_copy(update={"events": tuple(reversed(data.events))})) == report
    visible = tuple(e for e in data.events if not isinstance(e, Campaign) or e.target > data.as_of)
    assert calculate(client, data.model_copy(update={"events": visible})).backtest == report.backtest
    obsolete = tuple(e.model_copy(update={"occurred": data.as_of - timedelta(days=8)})
                     if isinstance(e, Price) else e for e in data.events)
    stale = calculate(client, data.model_copy(update={"events": obsolete}))
    assert "PRICE_STALE" in stale.alerts and stale.budget_gap_cents is None and stale.required_nodes == report.required_nodes
    conflict = next(e for e in data.events if isinstance(e, Demand)).model_copy(update={"required_nodes": 999})
    for invalid in (data.events + (conflict,), data.events[:4]):
        assert post(client, "/resources/forecast", data.model_copy(update={"events": invalid})).status_code == 422
    print("资源验收通过 | 业务过滤、重放、乱序、冲突、过期价格、迟到活动、预算热备、滚动回测")
