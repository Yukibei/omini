from datetime import date, timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ..contracts import Contract, Identifier

Nodes = Annotated[int, Field(strict=True, ge=0, le=10_000_000)]
Money = Annotated[int, Field(strict=True, ge=0, le=10**14)]


class Event(Contract):
    event_id: Identifier
    business_id: Identifier
    occurred: date
    received: date

    @model_validator(mode="after")
    def chronological(self) -> Self:
        if self.received < self.occurred:
            raise ValueError("接收日期早于事件发生日期")
        return self


class Demand(Event):
    kind: Literal["load"]
    required_nodes: Nodes


class Capacity(Event):
    kind: Literal["capacity"]
    active_nodes: Nodes


class Request(Event):
    kind: Literal["request"]
    minimum_nodes: Nodes
    target: date


class Policy(Event):
    kind: Literal["policy"]
    reserve_percent: Annotated[int, Field(strict=True, ge=0, le=100)]
    daily_budget_cents: Money


class Price(Event):
    kind: Literal["price"]
    daily_node_cents: Annotated[int, Field(strict=True, ge=1, le=10**10)]


class Campaign(Event):
    kind: Literal["campaign"]
    target: date
    peak_percent: Annotated[int, Field(strict=True, ge=100, le=1000)]


ResourceEvent = Annotated[Demand | Capacity | Request | Policy | Price | Campaign, Field(discriminator="kind")]


class Replay(Contract):
    schema_version: Literal["resource-v1"]
    business_id: Identifier
    as_of: date = Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))
    events: tuple[ResourceEvent, ...] = Field(min_length=1, max_length=5000)


class Snapshot(Contract):
    events: tuple[ResourceEvent, ...]
    duplicates: int
    similar: int
    excluded: int
    pending: int


def snapshot(data: Replay) -> Snapshot:
    by_id: dict[str, ResourceEvent] = {}
    excluded = pending = duplicates = 0
    for item in sorted(data.events, key=lambda e: (e.received, e.event_id)):
        if item.business_id != data.business_id:
            excluded += 1
            continue
        if item.received > data.as_of:
            pending += 1
            continue
        if isinstance(item, (Campaign, Request)) and item.target <= item.occurred:
            raise ValueError("活动和申请须指定未来日期")
        previous = by_id.get(item.event_id)
        if previous is not None:
            if previous.model_copy(update={"received": item.received}) != item:
                raise ValueError("相同事件 ID 对应不同内容")
            duplicates += 1
            continue
        by_id[item.event_id] = item

    # 事件均为日快照，近似内容不加总，保留不同事件 ID 供追溯。
    keys = {event.model_copy(update={"event_id": "", "received": event.occurred}) for event in by_id.values()}
    ordered = sorted(by_id.values(), key=lambda e: (e.occurred, e.received, e.event_id))
    return Snapshot(events=tuple(ordered), duplicates=duplicates, similar=len(ordered) - len(keys),
                    excluded=excluded, pending=pending)


class DayState:
    def __init__(self, events: tuple[ResourceEvent, ...], cutoff: date) -> None:
        self.loads: dict[date, Demand] = {}
        self.capacity: Capacity | None = None
        self.policy: Policy | None = None
        self.price: Price | None = None
        self.campaign: Campaign | None = None
        self.request: Request | None = None
        self.cutoff = cutoff
        self.target = cutoff + timedelta(days=1)
        for item in events:
            if item.received > cutoff:
                continue
            if isinstance(item, Demand):
                self.loads[item.occurred] = item
            elif isinstance(item, Capacity):
                self.capacity = item
            elif isinstance(item, Price):
                self.price = item
            elif isinstance(item, Policy):
                self.policy = item
            elif isinstance(item, Campaign) and item.target == self.target:
                self.campaign = item
            elif isinstance(item, Request) and item.target == self.target:
                self.request = item

    def window(self) -> list[Demand]:
        days = [self.cutoff - timedelta(days=i) for i in reversed(range(7))]
        return [self.loads[day] for day in days if day in self.loads]
