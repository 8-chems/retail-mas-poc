"""Data, Contract Net, regret auction and CP-SAT for the retail warehouse."""
from dataclasses import dataclass
import json
import pathlib
import networkx as nx
from ortools.sat.python import cp_model

D = pathlib.Path(__file__).resolve().parents[1] / "data"
_load = lambda n: json.loads((D / n).read_text())


@dataclass
class ProblemInstance:
    machines: dict
    employees: dict
    orders: dict
    routes: dict
    ops: dict
    horizon: int = 2000


def build_problem(stations_raw=None, employees_raw=None, orders_raw=None, horizon=2000) -> ProblemInstance:
    stations_raw = stations_raw if stations_raw is not None else _load("stations.json")
    employees_raw = employees_raw if employees_raw is not None else _load("employees.json")
    orders_raw = orders_raw if orders_raw is not None else _load("orders.json")

    machines = {m: (v["process"], v["eur_per_hour"]) for m, v in stations_raw.items()}
    employees = {e: set(v) for e, v in employees_raw.items()}
    orders, routes, ops = {}, {}, {}
    for p in orders_raw:
        orders[p["id"]] = (p["customer"], p["due_min_after_0800"], p["weight"])
        routes[p["id"]] = [o["id"] for o in p["operations"]]
        for o in p["operations"]:
            ops[o["id"]] = dict(order=p["id"], process=o["process"], alt=o["minutes"])
    return ProblemInstance(machines=machines, employees=employees, orders=orders, routes=routes, ops=ops, horizon=horizon)


DEFAULT_PROBLEM = build_problem()
MACHINES = DEFAULT_PROBLEM.machines
EMPLOYEES = DEFAULT_PROBLEM.employees
ORDERS = DEFAULT_PROBLEM.orders
ROUTES = DEFAULT_PROBLEM.routes
OPS = DEFAULT_PROBLEM.ops


def cost(o, m, prob: ProblemInstance = DEFAULT_PROBLEM):
    return prob.ops[o]["alt"][m] * prob.machines[m][1] / 60


def graph(prob: ProblemInstance = DEFAULT_PROBLEM):
    g = nx.DiGraph()
    for r in prob.routes.values():
        nx.add_path(g, r)
    return g


def earliest(busy, t, d):
    for a, b in sorted(busy):
        if t < b and a < t + d:
            t = b
    return t


def get_bids(op, plan, g, prob: ProblemInstance = DEFAULT_PROBLEM):
    """One bid per eligible station: earliest slot where station AND a skilled person are free."""
    rel = max([plan[p]["end"] for p in g.predecessors(op)], default=0)
    busy = lambda k, r: [(a["start"], a["end"]) for a in plan.values() if a[k] == r]
    bids = []
    for m, d in prob.ops[op]["alt"].items():
        options = []
        for e, skills in prob.employees.items():
            if prob.ops[op]["process"] in skills:
                t = rel
                while True:
                    t2 = earliest(busy("employee", e), earliest(busy("machine", m), t, d), d)
                    if t2 == t:
                        break
                    t = t2
                options.append((t, e))
        if not options:
            raise ValueError(f"No skilled employee for operation {op} ({prob.ops[op]['process']})")
        t, e = min(options)
        bids.append(dict(op=op, machine=m, employee=e, start=t, end=t + d, cost=cost(op, m, prob)))
    return bids


cheapest = lambda b: b["cost"]
contract_net = lambda b: b["cost"] + b["end"]


def auction(score=contract_net, regret=False, prob: ProblemInstance = DEFAULT_PROBLEM):
    """regret=False: announce the most urgent ready task. regret=True: bid on all ready tasks,
    serve first the one that loses most without its best bid: priority x (2nd best - best)."""
    g, plan, log = graph(prob), {}, []
    while len(plan) < len(prob.ops):
        ready = [o for o in g if o not in plan and all(p in plan for p in g.predecessors(o))]
        ready.sort(key=lambda o: (prob.orders[prob.ops[o]["order"]][1], o))

        def loss(o):
            s = sorted(map(score, get_bids(o, plan, g, prob)))
            if len(s) < 2:
                return 0
            return prob.orders[prob.ops[o]["order"]][2] * (s[1] - s[0])

        op = max(ready, key=loss) if regret else ready[0]
        bids = get_bids(op, plan, g, prob)
        win = min(bids, key=score)
        plan[op] = win
        log.append(dict(op=op, bids=[dict(b, score=round(score(b), 1)) for b in bids], winner=win["machine"]))
    return plan, log


def solve(down=None, frozen=None, previous=None, stability=0, limit=30, prob: ProblemInstance = DEFAULT_PROBLEM):
    mdl, H, frozen = cp_model.CpModel(), prob.horizon, frozen or {}
    S, E, X, Y = {}, {}, {}, {}
    res = {r: [] for r in [*prob.machines, *prob.employees]}
    for o, info in prob.ops.items():
        S[o], E[o] = mdl.NewIntVar(0, H, "s" + o), mdl.NewIntVar(0, H, "e" + o)
        dur = mdl.NewIntVar(0, H, "d" + o)
        mdl.Add(E[o] == S[o] + dur)
        for m, d in info["alt"].items():
            x = X[o, m] = mdl.NewBoolVar(o + m)
            mdl.Add(dur == d).OnlyEnforceIf(x)
            res[m].append(mdl.NewOptionalIntervalVar(S[o], d, E[o], x, "i" + o + m))
        for e, skills in prob.employees.items():
            if info["process"] in skills:
                y = Y[o, e] = mdl.NewBoolVar(o + e)
                res[e].append(mdl.NewOptionalIntervalVar(S[o], dur, E[o], y, "w" + o + e))
        mdl.AddExactlyOne(v for k, v in X.items() if k[0] == o)
        mdl.AddExactlyOne(v for k, v in Y.items() if k[0] == o)
    for a, b in graph(prob).edges:
        mdl.Add(S[b] >= E[a])
    for iv in res.values():
        mdl.AddNoOverlap(iv)
    for o, a in frozen.items():
        mdl.Add(S[o] == a["start"])
        mdl.Add(X[o, a["machine"]] == 1)
        mdl.Add(Y[o, a["employee"]] == 1)
    if down:
        for o in prob.ops:
            if o not in frozen:
                mdl.Add(S[o] >= down[1])
                if (o, down[0]) in X:
                    mdl.Add(X[o, down[0]] == 0)
    span = mdl.NewIntVar(0, H, "span")
    mdl.AddMaxEquality(span, list(E.values()))
    tard = []
    for p, r in prob.routes.items():
        T = mdl.NewIntVar(0, H, "t" + p)
        mdl.AddMaxEquality(T, [E[r[-1]] - prob.orders[p][1], 0])
        tard.append(prob.orders[p][2] * T)
    obj = 400 * sum(tard) + 100 * span + sum(int(cost(o, m, prob) * 100) * x for (o, m), x in X.items())
    if previous and stability:
        for o in prob.ops:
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
    plan = {
        o: dict(
            op=o,
            machine=next(m for (q, m), x in X.items() if q == o and sv.Value(x)),
            employee=next(e for (q, e), y in Y.items() if q == o and sv.Value(y)),
            start=sv.Value(S[o]),
            end=sv.Value(E[o]),
        )
        for o in prob.ops
    }
    for o, a in plan.items():
        a["cost"] = cost(o, a["machine"], prob)
    return plan, dict(status=sv.StatusName(st))


def validate(plan, down=None, prob: ProblemInstance = DEFAULT_PROBLEM):
    err = [
        o + " skill/duration"
        for o, a in plan.items()
        if prob.ops[o]["process"] not in prob.employees[a["employee"]]
        or a["end"] - a["start"] != prob.ops[o]["alt"][a["machine"]]
    ]
    err += [f"{x}>{y} precedence" for x, y in graph(prob).edges if plan[y]["start"] < plan[x]["end"]]
    for k in ("machine", "employee"):
        err += [
            f'{a["op"]}/{b["op"]} {k} overlap'
            for a in plan.values()
            for b in plan.values()
            if a["op"] < b["op"] and a[k] == b[k] and a["start"] < b["end"] and b["start"] < a["end"]
        ]
    if down and any(a["machine"] == down[0] and a["end"] > down[1] for a in plan.values()):
        err.append("uses failed station")
    return err


def kpis(plan, prob: ProblemInstance = DEFAULT_PROBLEM):
    late = {p: max(0, plan[r[-1]]["end"] - prob.orders[p][1]) for p, r in prob.routes.items()}
    span, money = max(a["end"] for a in plan.values()), sum(a["cost"] for a in plan.values())
    return dict(
        makespan=span,
        cost=round(money, 1),
        late_orders=sum(t > 0 for t in late.values()),
        late_minutes=sum(late.values()),
        Z=round(4 * sum(prob.orders[p][2] * t for p, t in late.items()) + money + span),
    )
