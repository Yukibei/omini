from datetime import date, timedelta
from math import ceil
from statistics import linear_regression, mean
from typing import Literal

from ..contracts import Contract
from .events import DayState, Demand, Replay, ResourceEvent, snapshot


class Prediction(Contract):
    target: date
    input_ids: tuple[str, ...]
    mean_nodes: float
    daily_trend: float
    peak_percent: int
    predicted_load: int


class BacktestPoint(Contract):
    target: date
    predicted: int
    actual: int
    previous_day: int
    previous_week: int


class Backtest(Contract):
    points: tuple[BacktestPoint, ...]
    skipped_days: int
    mean_absolute_error: float | None
    persistence_error: float | None
    weekly_error: float | None


class CapacityReport(Contract):
    algorithm: Literal["weekly-trend-v1"] = "weekly-trend-v1"
    business_id: str
    as_of: date
    duplicates: int
    similar: int
    excluded: int
    pending: int
    prediction: Prediction
    constraint_ids: tuple[str, ...]
    current_nodes: int
    requested_minimum: int
    reserve_nodes: int
    required_nodes: int
    shortage: int
    surplus: int
    daily_budget_cents: int
    daily_cost_cents: int | None
    budget_gap_cents: int | None
    affordable_nodes: int | None
    alerts: tuple[str, ...]
    recommendation: str
    limitations: tuple[str, ...]
    backtest: Backtest


def predict(state: DayState, window: list[Demand]) -> Prediction:
    values = [event.required_nodes for event in window]
    average = mean(values)
    slope, _ = linear_regression(range(7), values)
    # 七日窗口的中心在第 4 天，到次日相隔 4 天。
    trend_load = max(0, average + 4 * slope)
    multiplier = state.campaign.peak_percent if state.campaign else 100
    ids = [item.event_id for item in window]
    if state.campaign:
        ids.append(state.campaign.event_id)
    return Prediction(target=state.target, input_ids=tuple(ids), mean_nodes=round(average, 3),
                      daily_trend=round(slope, 3), peak_percent=multiplier,
                      predicted_load=ceil(round(trend_load * multiplier / 100, 9)))


def backtest(data: Replay, events: tuple[ResourceEvent, ...], current: DayState) -> Backtest:
    points: list[BacktestPoint] = []
    first = max(min(current.loads) + timedelta(days=7), data.as_of - timedelta(days=89))
    days = (data.as_of - first).days + 1
    for offset in range(days):
        target = first + timedelta(days=offset)
        observed = current.loads.get(target)
        if observed is None:
            continue
        historical = DayState(events, target - timedelta(days=1))
        window = historical.window()
        if len(window) < 7:
            continue
        points.append(BacktestPoint(target=target, predicted=predict(historical, window).predicted_load,
                                    actual=observed.required_nodes, previous_day=window[-1].required_nodes,
                                    previous_week=window[0].required_nodes))

    return Backtest(
        points=tuple(points), skipped_days=days - len(points),
        mean_absolute_error=round(mean(abs(p.actual - p.predicted) for p in points), 3) if points else None,
        persistence_error=round(mean(abs(p.actual - p.previous_day) for p in points), 3) if points else None,
        weekly_error=round(mean(abs(p.actual - p.previous_week) for p in points), 3) if points else None,
    )


def forecast(data: Replay) -> CapacityReport:
    source = snapshot(data)
    state = DayState(source.events, data.as_of)
    window = state.window()
    if len(window) != 7:
        raise ValueError("需要截止日及之前连续七天的负载")
    if state.capacity is None or state.policy is None:
        raise ValueError("缺少当前容量或预算热备策略")
    prediction = predict(state, window)
    minimum = state.request.minimum_nodes if state.request else 0
    base = max(prediction.predicted_load, minimum)
    reserve = (base * state.policy.reserve_percent + 99) // 100
    total = base + reserve
    difference = total - state.capacity.active_nodes
    budget = state.policy.daily_budget_cents
    alerts: list[str] = []
    if difference > 0:
        alerts.append("CAPACITY_SHORTAGE")
    if (data.as_of - state.capacity.occurred).days > 7:
        alerts.append("CAPACITY_STALE")
    cost = gap = affordable = None
    if state.price is None or (data.as_of - state.price.occurred).days > 7:
        alerts.append("PRICE_UNAVAILABLE" if state.price is None else "PRICE_STALE")
    else:
        cost = total * state.price.daily_node_cents
        affordable = budget // state.price.daily_node_cents
        gap = max(0, cost - budget)
        if gap:
            alerts.append("OVER_BUDGET")
    results = backtest(data, source.events, state)
    if not results.points:
        alerts.append("NO_BACKTEST")
    elif results.mean_absolute_error > min(results.persistence_error, results.weekly_error):
        alerts.append("BASELINE_BETTER")
    action = f"建议复核新增 {difference} 台的需求" if difference > 0 else "现有容量覆盖预计需求，请复核余量"
    if gap is None:
        action += "，请补充有效单价后核算预算"
    elif gap:
        action += f"，每日预算缺口 {gap // 100}.{gap % 100:02d} 元，请负责人确认"
    return CapacityReport(
        business_id=data.business_id, as_of=data.as_of, duplicates=source.duplicates,
        similar=source.similar, excluded=source.excluded, pending=source.pending, prediction=prediction,
        constraint_ids=tuple(e.event_id for e in (state.capacity, state.request, state.price, state.policy) if e),
        current_nodes=state.capacity.active_nodes, requested_minimum=minimum,
        reserve_nodes=reserve, required_nodes=total, shortage=max(0, difference), surplus=max(0, -difference),
        daily_budget_cents=budget, daily_cost_cents=cost, budget_gap_cents=gap, affordable_nodes=affordable,
        alerts=tuple(alerts), recommendation=action + "。",
        limitations=("按同规格服务器的日峰值等效台数估算，未覆盖机型差异。",
                     "仅外推次日，历史峰值和临时活动可能造成偏差。预算按整池每日人民币分计算。"),
        backtest=results,
    )
