from dataclasses import dataclass
from uuid import UUID

import httpx
from pydantic import BaseModel

from client import Label, Opinion, Revise, Run, post, start, submit


CONTEXT = "订单超时补偿。仅关闭指定单一商家、已过期、状态为待支付或重试中的订单，不得影响其他商家。"
PREFIX = """UPDATE orders SET status = 'CLOSED'
WHERE merchant_id = 7182 AND expires_at < '2026-12-19 00:00:00'"""
CONDITION = "status = 'PENDING' OR status = 'RETRY'"
ORIGINAL = f"{PREFIX}\n  AND {CONDITION}"
REVISED = f"{PREFIX}\n  AND ({CONDITION})"


@dataclass(frozen=True)
class Case:
    title: str
    context: str
    original: str
    change: str
    revised: str


REFUND = """UPDATE refund_requests SET state = 'ON_HOLD'
WHERE state = 'QUEUED' AND created_at < '2026-12-01'"""
CASES = {
    "orders": Case("订单超时补偿", CONTEXT, ORIGINAL, "给两个状态条件加上括号", REVISED),
    "refund": Case(
        "退款批次暂停",
        "共享退款表中，运营只获准暂停一家商户积压的待处理退款。商户由 merchant_id 区分，其他商户应继续处理。",
        REFUND, "增加商户范围约束", REFUND + "\n  AND merchant_id = 7182",
    ),
}


class Revision(BaseModel):
    revisionId: UUID
    sqlText: str
    businessContext: str


def display(run: Run, ai: bool = False) -> None:
    print(f"工单 {run.ticketId}   运行 {run.runId}")
    if run.status != "SUCCEEDED":
        raise SystemExit(f"评审中止  {run.status}  {run.errorCode or ''}")
    report = run.report()
    score = "未评分" if report.risk_score is None else f"{report.risk_score}/10"
    print(f"综合风险 {report.risk_level}  {score}   {report.analysis_mode}   {report.rule_version}")
    for stmt in report.statements:
        tables = ", ".join(t.table_name for t in stmt.tables) or "无表引用"
        print(f"  #{stmt.index}  {stmt.kind}  {tables}   AST {stmt.feature}   模板 {stmt.template_fingerprint[:12]}")
    for finding in report.findings:
        print(f"  #{finding.statement_index}  {finding.source}  {finding.severity}  {finding.code}  {finding.message}")
    model = next(t for t in report.tool_trace if t.name == "llm-review")
    if report.model_status == "SUCCEEDED":
        tokens = f"输入 {model.input_tokens} / 输出 {model.output_tokens} tokens" if (
            model.input_tokens is not None and model.output_tokens is not None) else "服务商未完整返回用量"
        print(f"模型 {report.model_name}  {report.model_status}  {model.duration_ms} ms  {tokens}")
        print(f"研判  {report.summary}")
    elif report.model_profile == "disabled":
        print("模型未启用，本次只检查规则。")
    else:
        print(f"模型 {report.model_name}  {report.model_status}  {model.duration_ms} ms  {model.error_code or model.status}，保留规则结果。")
        if model.input_tokens is not None and model.output_tokens is not None:
            print(f"  服务商用量  输入 {model.input_tokens} / 输出 {model.output_tokens} tokens")
    for note in report.uncertainties:
        print(f"  待确认  {note}")
    for note in report.recommendations:
        print(f"  建议    {note}")
    if ai and report.model_status != "SUCCEEDED":
        if report.model_status == "NOT_CONFIGURED":
            raise SystemExit("未完成 AI 研判。请先配置并运行 bash scripts/ai/start.sh。")
        raise SystemExit("未完成 AI 研判，已停止后续提交。结果未知时请先核对服务商记录。")


def review_input(client: httpx.Client, run: Run) -> None:
    risk = input("人工复核 LOW / MEDIUM / HIGH / CRITICAL / UNKNOWN，回车跳过 > ").strip().upper()
    if not risk:
        return
    if risk not in {"LOW", "MEDIUM", "HIGH", "CRITICAL", "UNKNOWN"}:
        raise SystemExit("复核等级无效，未写入。")
    reason = input("复核理由 > ").strip()
    if not reason:
        raise SystemExit("复核理由为空，未写入。")
    path = f"/review-runs/{run.runId}/labels"
    response = post(client, path, Opinion(riskLevel=risk, reason=reason)).raise_for_status()
    saved = Label.model_validate_json(response.content)
    print(f"已保存复核 #{saved.labelId}  原结论 {run.report().risk_level}  人工结论 {saved.riskLevel}")


def pair_input(case: Case) -> tuple[str, str]:
    context = case.context + " 这是两个互斥的备选方案，请分别评估第 1、2 条语句的影响范围，每条各给一条证据。"
    return case.original + ";\n" + case.revised, context


def show_pair(case: Case) -> None:
    print(f"合成评审  {case.title}  /  两个备选方案，仅解析，整单取最高风险")
    print(case.context)
    print(f"方案 1\n{case.original}\n方案 2\n{case.revised}")


def replay_review(java: httpx.Client, run_id: UUID) -> None:
    run = Run.model_validate_json(java.get(f"/review-runs/{run_id}").raise_for_status().content)
    report = run.report()
    if report.run_id != run_id or report.revision_id != run.revisionId:
        raise SystemExit("历史报告与工单版本不匹配")
    path = f"/review-tickets/{run.ticketId}/revisions/{run.revisionId}"
    revision = Revision.model_validate_json(java.get(path).raise_for_status().content)
    print("\n01  历史工单回放  /  读取已保存的评审，不重新请求模型")
    # 只有与内置合成工单逐字匹配，才能在录屏和日志中展示完整输入。
    for case in CASES.values():
        if pair_input(case) == (revision.sqlText, revision.businessContext):
            show_pair(case)
            break
    print("\n02  已存报告  /  逐条证据与人工复核建议")
    display(run)


def compare_candidates(java: httpx.Client, ai: bool, interactive: bool, case: Case) -> None:
    show_pair(case)
    run = submit(java, *pair_input(case), ai=ai)
    display(run, ai)
    if interactive:
        review_input(java, run)


def orders(java: httpx.Client, ai: bool, interactive: bool, case: Case) -> None:
    print(f"\n01  {case.title}  /  合成工单，SQL 仅解析")
    print(case.context)
    print("原提案\n" + case.original)
    first = submit(java, case.original, case.context, ai=ai)
    display(first, ai)
    if interactive:
        review_input(java, first)
    print(f"\n02  同工单修订  /  {case.change}")
    print(case.revised)
    change = Revise(sqlText=case.revised, businessContext=case.context, expectedRevisionId=first.revisionId)
    response = post(java, f"/review-tickets/{first.ticketId}/revisions", change).raise_for_status()
    revision = Revision.model_validate_json(response.content)
    second = start(java, first.ticketId, revision.revisionId, ai)
    display(second, ai)
    old, new = first.report(), second.report()
    print(f"版本对照  {old.statements[0].feature} → {new.statements[0].feature}   "
          f"风险 {old.risk_level} → {new.risk_level}   等待人工复核")
    if interactive:
        review_input(java, second)
