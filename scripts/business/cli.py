import argparse
from pathlib import Path
from uuid import UUID

import httpx
from pydantic import TypeAdapter, ValidationError

from checks import calculate, verify_capacity, verify_feedback, verify_snapshot
from client import Label, Opinion, Run, post, submit
from evaluate import compare_reports, evaluate
from omini_review.resources.events import Replay
from scenarios.orders import CASES, CONTEXT, ORIGINAL, compare_candidates, display, orders, replay_review
from scenarios.workload import Plan, workload


def capacity(client: httpx.Client, path: Path, verify: bool) -> None:
    data = Replay.model_validate_json(path.read_bytes())
    report = calculate(client, data)
    Path("logs/forecast.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    test = report.backtest
    print(f"业务 {report.business_id}   次日预测 {report.prediction.target}   {report.algorithm}")
    print(f"预计负载 {report.prediction.predicted_load} 台 | 热备 {report.reserve_nodes} 台 |"
          f" 合计 {report.required_nodes} 台 | 现有 {report.current_nodes} 台")
    print(report.recommendation, " ".join(report.alerts))
    print(f"回测 {len(test.points)} 天，平均绝对误差（台）  趋势 {test.mean_absolute_error}"
          f"  前一天 {test.persistence_error}  上周同期 {test.weekly_error}")
    if verify:
        verify_capacity(client, data, report)


def scenario_options(scenario: argparse.ArgumentParser, name: str) -> None:
    if name == "replay":
        scenario.add_argument("run", type=UUID)
    elif name != "workload":
        scenario.add_argument("--case", choices=tuple(CASES), default="orders")
        scenario.add_argument("--pair", action="store_true", help="两条候选语句在同一次运行中评审")
        scenario.add_argument("--ai", action="store_true", help="显式请求模型，可能计费")
        scenario.add_argument("--interactive", action="store_true", help="逐版输入人工复核")
    if name != "orders":
        scenario.add_argument("--throughput", type=int, default=25, help="每台每五分钟承载请求数")
        scenario.add_argument("--active", type=int, default=20, help="现有台数")
        scenario.add_argument("--budget", type=int, default=240, help="每日预算（元）")
        scenario.add_argument("--peak", type=int, default=150, help="活动峰值百分比")
        scenario.add_argument("--price", type=int, default=10, help="单台日价（元）")
        scenario.add_argument("--reserve", type=int, default=15, help="热备百分比")


def main() -> None:
    parser = argparse.ArgumentParser(description="omini 本地业务入口")
    commands = parser.add_subparsers(dest="action", required=True)
    review = commands.add_parser("review")
    review.add_argument("--file", type=Path)
    review.add_argument("--context")
    review.add_argument("--ai", action="store_true", help="发送规范化证据及业务上下文给配置的模型")
    for action in ("history", "label"):
        command = commands.add_parser(action)
        command.add_argument("run", type=UUID)
        if action == "label":
            command.add_argument("risk", choices=["LOW", "MEDIUM", "HIGH", "CRITICAL", "UNKNOWN"])
            command.add_argument("reason")
            command.add_argument("--key", required=True)
    commands.add_parser("forecast").add_argument("--file", type=Path)
    for name in ("orders", "demo", "workload", "replay"):
        scenario_options(commands.add_parser(name), name)
    commands.add_parser("compare")
    commands.add_parser("evaluate")
    commands.add_parser("verify")
    args = parser.parse_args()
    verify = args.action == "verify"
    with httpx.Client(base_url="http://127.0.0.1:8080/api", trust_env=False, timeout=10) as java, \
            httpx.Client(base_url="http://127.0.0.1:8001/v1", trust_env=False, timeout=10) as python:
        if args.action in ("orders", "demo", "workload", "replay"):
            if args.action != "orders":
                plan = Plan(throughput=args.throughput, active=args.active, budget=args.budget,
                            peak=args.peak, price=args.price, reserve=args.reserve)
            if args.action == "replay":
                replay_review(java, args.run)
            elif args.action != "workload":
                assess = compare_candidates if args.pair else orders
                assess(java, args.ai, args.interactive, CASES[args.case])
            if args.action != "orders":
                print("\n03  容量预测  /  公开请求量回放，机器规格与费用为假设")
                workload(python, plan)
        elif args.action == "compare":
            compare_reports()
        elif args.action == "review":
            sql = args.file.read_text(encoding="utf-8-sig") if args.file else ORIGINAL
            context = args.context or ("本地评审，不执行 SQL" if args.file else CONTEXT)
            display(submit(java, sql, context, ai=args.ai), args.ai)
        elif args.action in ("label", "history"):
            path = f"/review-runs/{args.run}"
            if args.action == "label":
                body = Opinion(riskLevel=args.risk, reason=args.reason)
                post(java, path + "/labels", body, args.key).raise_for_status()
            display(Run.model_validate_json(java.get(path).raise_for_status().content))
            labels = TypeAdapter(list[Label]).validate_json(java.get(path + "/labels").raise_for_status().content)
            for label in labels:
                print(f"复核 #{label.labelId}  {label.reviewerId}  {label.riskLevel}")
        if verify:
            verify_snapshot(python)
            verify_feedback(java)
        if verify or args.action == "forecast":
            fixture = Path(__file__).parent / "fixtures/resources.json"
            capacity(python, fixture if verify else args.file or fixture, verify)
        if verify or args.action == "evaluate":
            result = evaluate(java)
            if verify:
                assert not result.missed and not result.false_alarms
                assert result.tools_ok == len(result.observations)


if __name__ == "__main__":
    try:
        main()
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        raise SystemExit(f"数据校验失败 {issue['loc']} {issue['type']}") from None
    except (TimeoutError, ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    except httpx.HTTPStatusError as error:
        raise SystemExit(f"接口拒绝请求，HTTP {error.response.status_code}，请核对输入、工单版本和幂等键。") from None
    except httpx.RequestError:
        raise SystemExit("本地服务不可用，请用 bash scripts/local.sh status 核对服务。") from None
