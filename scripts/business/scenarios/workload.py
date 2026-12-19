import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from math import ceil
from pathlib import Path

import httpx
from pydantic import Field

from checks import calculate
from omini_review.contracts import Contract
from omini_review.resources.events import Campaign, Capacity, Demand, Policy, Price, Replay, ResourceEvent
from omini_review.resources.forecast import CapacityReport


SOURCE = Path("logs/elb_request_count_8c0756.csv")
BUSINESS = "nab-elb-8c0756"


class Plan(Contract):
    throughput: int = Field(ge=1)
    active: int = Field(ge=0, le=10_000_000)
    budget: int = Field(ge=0, le=10**12)
    peak: int = Field(ge=100, le=1000)
    reserve: int = Field(ge=0, le=100)
    price: int = Field(ge=1, le=10**8)


class Observation(Contract):
    day: date
    samples: int
    peak: int


class Experiment(Contract):
    source: str
    assumption: Plan
    observations: tuple[Observation, ...]
    baseline: CapacityReport
    campaign: CapacityReport
    observed_load: int


def read_trace() -> list[Observation]:
    days: defaultdict[date, list[int]] = defaultdict(list)
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream)
        if next(rows) != ["timestamp", "value"]:
            raise ValueError("采样文件列名不匹配")
        for timestamp, value in rows:
            day = datetime.fromisoformat(timestamp).date()
            days[day].append(int(float(value)))
    return [Observation(day=d, samples=len(values), peak=max(values)) for d, values in sorted(days.items())]


def replay(history: list[Observation], plan: Plan) -> Replay:
    cutoff = history[-1].day
    events: list[ResourceEvent] = [
        Demand(kind="load", event_id=f"elb-{o.day}", business_id=BUSINESS, occurred=o.day, received=o.day,
               required_nodes=ceil(o.peak / plan.throughput)) for o in history
    ]
    events.extend((
        Capacity(kind="capacity", event_id="fleet", business_id=BUSINESS, occurred=cutoff,
                 received=cutoff, active_nodes=plan.active),
        Price(kind="price", event_id="price", business_id=BUSINESS, occurred=cutoff,
              received=cutoff, daily_node_cents=plan.price * 100),
        Policy(kind="policy", event_id="budget", business_id=BUSINESS, occurred=cutoff,
               received=cutoff, reserve_percent=plan.reserve, daily_budget_cents=plan.budget * 100),
    ))
    return Replay(schema_version="resource-v1", business_id=BUSINESS, as_of=cutoff, events=tuple(events))


def workload(client: httpx.Client, plan: Plan) -> None:
    observations = read_trace()
    usable = [o for o in observations if o.samples >= 288 * 0.95]
    history, target = usable[:-1], usable[-1]
    inputs = replay(history, plan)
    if inputs.as_of + timedelta(days=1) != target.day:
        raise ValueError("留出日与预测窗口不连续")
    missing = sum(288 - o.samples for o in usable)
    print(f"公开数据  NAB / AWS ELB    {usable[0].day} 至 {target.day}    "
          f"{sum(o.samples for o in usable)} 个观测点")
    print(f"剔除 {len(observations)-len(usable)} 个覆盖不足 95% 的日期。保留日期缺 {missing} 点，未插值。")
    print(f"假设  每台每 5 分钟承载 {plan.throughput} 次请求，现有 {plan.active} 台，"
          f"热备 {plan.reserve}%，每台每天 {plan.price} 元，日预算 {plan.budget} 元")
    print("最近七天观测峰值   " + "  ".join(str(item.peak) for item in history[-7:]))
    base = calculate(client, inputs)
    campaign = Campaign(kind="campaign", event_id="peak", business_id=BUSINESS,
                        occurred=inputs.as_of, received=inputs.as_of, target=target.day, peak_percent=plan.peak)
    stress = calculate(client, inputs.model_copy(update={"events": (*inputs.events, campaign)}))
    for label, report in (("常规预测", base), (f"活动假设 ×{plan.peak/100:.2f}", stress)):
        print(f"  {label}   负载 {report.prediction.predicted_load} + 热备 {report.reserve_nodes}"
              f" = {report.required_nodes} 台   日成本 {report.daily_cost_cents / 100:.2f} 元")
        print(f"  {report.recommendation}")
    actual = ceil(target.peak / plan.throughput)
    print(f"留出日 {target.day}  观测峰值 {target.peak} 次，折算 {actual} 台，"
          f"常规预测偏差 {base.prediction.predicted_load-actual:+d} 台（不含热备）")
    test = base.backtest
    print(f"此前 {len(test.points)} 天滚动回测 MAE（台）   趋势 {test.mean_absolute_error}"
          f"   昨日 {test.persistence_error}   上周同期 {test.weekly_error}")
    if "BASELINE_BETTER" in base.alerts:
        print("趋势法的平均误差高于简单基线，建议结合历史峰值人工复核。")
    result = Experiment(source=SOURCE.name, assumption=plan, observations=tuple(observations),
                        baseline=base, campaign=stress, observed_load=actual)
    Path("logs/nab-forecast.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
