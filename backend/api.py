from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import engine as en

app = FastAPI(title="Retail warehouse multi-agent PoC")
METHODS = ["cheapest", "contract_net", "regret", "cpsat"]

class Request(BaseModel):
    method: str = "regret"
    down_station: str | None = None
    down_from: int = 180  # minutes after 08:00 (180 = 11:00)

def run(method):
    if method == "cpsat":
        plan, info = en.solve(limit=30)
        return plan, [], info["status"]
    plan, log = en.auction(en.cheapest if method == "cheapest" else en.contract_net, method == "regret")
    return plan, log, "heuristic"

@app.post("/schedule")
def schedule(r: Request):
    if r.method not in METHODS:
        raise HTTPException(400, "unknown method")
    plan, log, status = run(r.method)
    if r.down_station:
        if r.down_station not in en.MACHINES:
            raise HTTPException(400, "unknown station")
        # keep finished or running work, except work interrupted on the failed station
        frozen = {o: a for o, a in plan.items() if a["start"] < r.down_from
                  and not (a["machine"] == r.down_station and a["end"] > r.down_from)}
        plan, info = en.solve(down=(r.down_station, r.down_from), frozen=frozen,
                              previous=plan, stability=2, limit=30)
        log, status = [], info["status"]
    errors = en.validate(plan, (r.down_station, r.down_from) if r.down_station else None)
    return dict(plan=list(plan.values()), log=log, status=status, kpis=en.kpis(plan), errors=errors)
