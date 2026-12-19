from time import monotonic, sleep
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel

from omini_review.contracts import ReviewReport


class Create(BaseModel):
    sqlText: str
    businessContext: str


class Revise(Create):
    expectedRevisionId: UUID


class Ticket(BaseModel):
    ticketId: UUID
    currentRevisionId: UUID


class Start(BaseModel):
    revisionId: UUID
    useModel: bool


class Run(BaseModel):
    runId: UUID
    ticketId: UUID
    revisionId: UUID
    status: str
    errorCode: str | None
    reportJson: str | None

    def report(self) -> ReviewReport:
        if self.status != "SUCCEEDED" or self.reportJson is None:
            raise RuntimeError(f"评审未完成 {self.runId} {self.status} {self.errorCode}")
        return ReviewReport.model_validate_json(self.reportJson)


class Opinion(BaseModel):
    riskLevel: str
    reason: str


class Label(Opinion):
    labelId: int
    runId: UUID
    reviewerId: str


class Summary(BaseModel):
    fingerprint: str
    ruleVersion: str
    reviews: int
    reviewed: int
    disagreements: int


class Failure(BaseModel):
    code: str


def post(client: httpx.Client, path: str, body: BaseModel, key: str | None = None) -> httpx.Response:
    return client.post(path, content=body.model_dump_json().encode(),
                       headers={"Content-Type": "application/json", "Idempotency-Key": key or str(uuid4())})


def submit(client: httpx.Client, sql: str, context: str, *, ai: bool = False) -> Run:
    body = Create(sqlText=sql, businessContext=context)
    ticket = Ticket.model_validate_json(post(client, "/review-tickets", body).raise_for_status().content)
    return start(client, ticket.ticketId, ticket.currentRevisionId, ai)


def start(client: httpx.Client, ticket_id: UUID, revision_id: UUID, ai: bool) -> Run:
    request = Start(revisionId=revision_id, useModel=ai)
    response = post(client, f"/review-tickets/{ticket_id}/runs", request)
    run = Run.model_validate_json(response.raise_for_status().content)
    if ai:
        print(f"正在评审  {run.runId}   请勿重复提交，可用 history 查询")
    deadline = monotonic() + (115 if ai else 40)
    while run.status in ("QUEUED", "RUNNING"):
        if monotonic() >= deadline:
            raise TimeoutError(f"等待超时，请按运行编号查询 {run.runId}")
        sleep(0.15)
        run = Run.model_validate_json(client.get(f"/review-runs/{run.runId}").raise_for_status().content)
    return run
