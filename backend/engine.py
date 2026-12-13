"""Data, Contract Net, regret auction and CP-SAT for the retail warehouse."""
import json, pathlib
import networkx as nx
from ortools.sat.python import cp_model
D = pathlib.Path(__file__).resolve().parents[1] / "data"
_load = lambda n: json.loads((D / n).read_text())
MACHINES = {m: (v["process"], v["eur_per_hour"]) for m, v in _load("stations.json").items()}
EMPLOYEES = {e: set(v) for e, v in _load("employees.json").items()}
ORDERS, ROUTES, OPS = {}, {}, {}
for p in _load("orders.json"):
    ORDERS[p["id"]] = (p["customer"], p["due_min_after_0800"], p["weight"])
    ROUTES[p["id"]] = [o["id"] for o in p["operations"]]
    for o in p["operations"]:
        OPS[o["id"]] = dict(order=p["id"], process=o["process"], alt=o["minutes"])

def cost(o, m):
    return OPS[o]["alt"][m] * MACHINES[m][1] / 60

def graph():
    g = nx.DiGraph()
    for r in ROUTES.values():
        nx.add_path(g, r)
    return g

def earliest(busy, t, d):
    for a, b in sorted(busy):
        if t < b and a < t + d:
            t = b
    return t

def get_bids(op, plan, g):
    """One bid per eligible station: earliest slot where station AND a skilled person are free."""
    rel = max([plan[p]["end"] for p in g.predecessors(op)], default=0)
    busy = lambda k, r: [(a["start"], a["end"]) for a in plan.values() if a[k] == r]
    bids = []
    for m, d in OPS[op]["alt"].items():
        options = []
        for e, skills in EMPLOYEES.items():
            if OPS[op]["process"] in skills:
                t = rel
                while True:
                    t2 = earliest(busy("employee", e), earliest(busy("machine", m), t, d), d)
                    if t2 == t:
                        break
                    t = t2
                options.append((t, e))
        t, e = min(options)
        bids.append(dict(op=op, machine=m, employee=e, start=t, end=t + d, cost=cost(op, m)))
    return bids

cheapest = lambda b: b["cost"]
contract_net = lambda b: b["cost"] + b["end"]

def auction(score=contract_net, regret=False):
    """regret=False: announce the most urgent ready task. regret=True: bid on all ready tasks,
    serve first the one that loses most without its best bid: priority x (2nd best - best)."""
    g, plan, log = graph(), {}, []
    while len(plan) < len(OPS):
        ready = [o for o in g if o not in plan and all(p in plan for p in g.predecessors(o))]
        ready.sort(key=lambda o: (ORDERS[OPS[o]["order"]][1], o))
        def loss(o):
            s = sorted(map(score, get_bids(o, plan, g)))
            return ORDERS[OPS[o]["order"]][2] * (s[1] - s[0])
        op = max(ready, key=loss) if regret else ready[0]
        bids = get_bids(op, plan, g)
        win = min(bids, key=score)
        plan[op] = win
        log.append(dict(op=op, bids=[dict(b, score=round(score(b), 1)) for b in bids], winner=win["machine"]))
    return plan, log

def solve(down=None, frozen=None, previous=None, stability=0, limit=30):
    mdl, H, frozen = cp_model.CpModel(), 2000, frozen or {}
    S, E, X, Y = {}, {}, {}, {}
    res = {r: [] for r in [*MACHINES, *EMPLOYEES]}
    for o, info in OPS.items():
        S[o], E[o] = mdl.NewIntVar(0, H, "s" + o), mdl.NewIntVar(0, H, "e" + o)
        dur = mdl.NewIntVar(0, H, "d" + o)
        mdl.Add(E[o] == S[o] + dur)
        for m, d in info["alt"].items():
            x = X[o, m] = mdl.NewBoolVar(o + m)
            mdl.Add(dur == d).OnlyEnforceIf(x)
            res[m].append(mdl.NewOptionalIntervalVar(S[o], d, E[o], x, "i" + o + m))
        for e, skills in EMPLOYEES.items():
            if info["process"] in skills:
                y = Y[o, e] = mdl.NewBoolVar(o + e)
                res[e].append(mdl.NewOptionalIntervalVar(S[o], dur, E[o], y, "w" + o + e))
        mdl.AddExactlyOne(v for k, v in X.items() if k[0] == o)
        mdl.AddExactlyOne(v for k, v in Y.items() if k[0] == o)
    for a, b in graph().edges:
        mdl.Add(S[b] >= E[a])
    for iv in res.values():
        mdl.AddNoOverlap(iv)
    for o, a in frozen.items():
        mdl.Add(S[o] == a["start"]); mdl.Add(X[o, a["machine"]] == 1); mdl.Add(Y[o, a["employee"]] == 1)
    if down:
        for o in OPS:
            if o not in frozen:
                mdl.Add(S[o] >= down[1])
                if (o, down[0]) in X:
                    mdl.Add(X[o, down[0]] == 0)
    span = mdl.NewIntVar(0, H, "span")
    mdl.AddMaxEquality(span, list(E.values()))
    tard = []
    for p, r in ROUTES.items():
        T = mdl.NewIntVar(0, H, "t" + p)
        mdl.AddMaxEquality(T, [E[r[-1]] - ORDERS[p][1], 0])
        tard.append(ORDERS[p][2] * T)
    obj = 400 * sum(tard) + 100 * span + sum(int(cost(o, m) * 100) * x for (o, m), x in X.items())
    if previous and stability:
        for o in OPS:
            if o not in frozen:
                dv = mdl.NewIntVar(0, H, "m" + o)
                mdl.AddAbsEquality(dv, S[o] - previous[o]["start"])
                obj += 100 * stability * dv
    mdl.Minimize(obj)
    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds, sv.parameters.num_workers = limit, 8
    st = sv.Solve(mdl)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(sv.StatusName(st))
    plan = {o: dict(op=o, machine=next(m for (q, m), x in X.items() if q == o and sv.Value(x)),
                    employee=next(e for (q, e), y in Y.items() if q == o and sv.Value(y)),
                    start=sv.Value(S[o]), end=sv.Value(E[o])) for o in OPS}
    for o, a in plan.items():
        a["cost"] = cost(o, a["machine"])
    return plan, dict(status=sv.StatusName(st))

def validate(plan, down=None):
    err = [o + " skill/duration" for o, a in plan.items() if OPS[o]["process"] not in EMPLOYEES[a["employee"]]
           or a["end"] - a["start"] != OPS[o]["alt"][a["machine"]]]
    err += [f"{x}>{y} precedence" for x, y in graph().edges if plan[y]["start"] < plan[x]["end"]]
    for k in ("machine", "employee"):
        err += [f'{a["op"]}/{b["op"]} {k} overlap' for a in plan.values() for b in plan.values()
                if a["op"] < b["op"] and a[k] == b[k] and a["start"] < b["end"] and b["start"] < a["end"]]
    if down and any(a["machine"] == down[0] and a["end"] > down[1] for a in plan.values()):
        err.append("uses failed station")
    return err

def kpis(plan):
    late = {p: max(0, plan[r[-1]]["end"] - ORDERS[p][1]) for p, r in ROUTES.items()}
    span, money = max(a["end"] for a in plan.values()), sum(a["cost"] for a in plan.values())
    return dict(makespan=span, cost=round(money, 1), late_orders=sum(t > 0 for t in late.values()),
                late_minutes=sum(late.values()),
                Z=round(4 * sum(ORDERS[p][2] * t for p, t in late.items()) + money + span))
