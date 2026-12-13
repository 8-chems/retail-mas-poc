from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import engine as en

app = FastAPI(title="Retail warehouse multi-agent PoC")
METHODS = ["cheapest", "contract_net", "regret", "cpsat"]


class StationSpec(BaseModel):
    process: str
    eur_per_hour: float


class OperationSpec(BaseModel):
    id: str
    process: str
    minutes: dict[str, int]


class OrderSpec(BaseModel):
    id: str
    customer: str
    due_min_after_0800: int
    weight: int = 1
    operations: list[OperationSpec]


class Request(BaseModel):
    method: str = "regret"
    down_station: str | None = None
    down_from: int = 180  # minutes after 08:00 (180 = 11:00)
    stations: dict[str, StationSpec] | None = None
    employees: dict[str, list[str]] | None = None
    orders: list[OrderSpec] | None = None
    horizon: int = 2000


def run(method, prob: en.ProblemInstance):
    if method == "cpsat":
        plan, info = en.solve(limit=30, prob=prob)
        return plan, [], info["status"]
    plan, log = en.auction(en.cheapest if method == "cheapest" else en.contract_net, method == "regret", prob=prob)
    return plan, log, "heuristic"


@app.get("/health")
def health():
    return {"status": "ok", "methods": METHODS}


@app.post("/schedule")
def schedule(r: Request):
    if r.method not in METHODS:
        raise HTTPException(400, "unknown method")
    if r.stations or r.employees or r.orders:
        prob = en.build_problem(
            stations_raw={k: v.model_dump() for k, v in r.stations.items()} if r.stations else None,
            employees_raw=r.employees,
            orders_raw=[o.model_dump() for o in r.orders] if r.orders else None,
            horizon=r.horizon,
        )
    else:
        prob = en.DEFAULT_PROBLEM
        if r.horizon != 2000:
            prob = en.build_problem(horizon=r.horizon)

    try:
        plan, log, status = run(r.method, prob)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    if r.down_station:
        if r.down_station not in prob.machines:
            raise HTTPException(400, "unknown station")
        # keep finished or running work, except work interrupted on the failed station
        frozen = {
            o: a
            for o, a in plan.items()
            if a["start"] < r.down_from and not (a["machine"] == r.down_station and a["end"] > r.down_from)
        }
        plan, info = en.solve(
            down=(r.down_station, r.down_from),
            frozen=frozen,
            previous=plan,
            stability=2,
            limit=30,
            prob=prob,
        )
        log, status = [], info["status"]
    errors = en.validate(plan, (r.down_station, r.down_from) if r.down_station else None, prob=prob)
    return dict(plan=list(plan.values()), log=log, status=status, kpis=en.kpis(plan, prob=prob), errors=errors)
