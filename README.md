# Retail Replenishment Multi-Agent PoC

A proof-of-concept scheduling and dynamic rescheduling system for a **retail warehouse replenishment** workflow, comparing **decentralized multi-agent auction mechanisms** (Cheapest Bid, Contract Net, Regret Auction) against **centralized constraint programming** (Google OR-Tools CP-SAT).

---

## Objectives

- **Model a realistic warehouse replenishment pipeline**: Schedule store orders across sequential operations (*picking → labelling → loading*) with alternative stations (faster/pricier vs. slower/cheaper), cross-skilled employees, due dates, and priority weights.
- **Compare coordination paradigms**: Evaluate decentralized market-based agent bidding against a global exact/constraint solver on makespan, operating cost, tardiness, and composite score $Z$.
- **Handle live disruptions gracefully**: Simulate a station outage at any time after 08:00 and reschedule remaining work with minimal disruption to already-committed tasks (freezing running/completed work and penalizing start-time deviations).
- **Provide full decision explainability**: Visualize the resulting schedule on an interactive Gantt chart, inspect round-by-round agent bids in a bidding monitor, and benchmark all four methods side-by-side.

---

## Project Structure

```text
retail-mas-poc/
├── backend/
│   ├── engine.py          # Domain loader, auctions, CP-SAT solver, validator, KPIs
│   └── api.py             # FastAPI service exposing POST /schedule
├── dashboard/
│   └── app.py             # Streamlit + Plotly interactive control dashboard
├── data/
│   ├── make_data.py       # Synthetic dataset generator
│   ├── orders.json        # 5 store orders (14 operations total)
│   ├── stations.json      # 6 workstations (2 per process)
│   └── employees.json     # 4 cross-skilled warehouse employees
├── extensions/
│   ├── odoo/retail_mas_scheduler/  # Odoo 18 addon (MRP, Stock, HR Skills, Maintenance)
│   └── sap/                        # SAP S/4HANA OData connector & SAP BTP MTA
├── requirements.txt       # Python dependencies
└── README.md
```

---

## Synthetic Dataset (`data/`)

The default dataset models a single day starting at **08:00** (`t = 0` minutes):

- **5 Store Orders (`orders.json`) — 14 operations (`O11`–`O53`)**:
  | Order | Store | Due Time (after 08:00) | Weight | Route |
  |---|---|---|---|---|
  | `P1` | Paris store | 360 min (14:00) | 3 | Picking → Labelling → Loading |
  | `P2` | Lyon store | 480 min (16:00) | 2 | Picking → Labelling → Loading |
  | `P3` | Lille store | 600 min (18:00) | 1 | Labelling → Picking → Loading |
  | `P4` | Nantes store | 420 min (15:00) | 2 | Picking → Loading |
  | `P5` | Online shop | 540 min (17:00) | 3 | Picking → Labelling → Loading |

- **6 Workstations (`stations.json`)**:
  - **Picking**: `PICK-1` (€60/h, faster) · `PICK-2` (€38/h, cheaper)
  - **Labelling**: `LABEL-1` (€45/h, faster) · `LABEL-2` (€32/h, cheaper)
  - **Loading**: `DOCK-1` (€30/h, faster) · `DOCK-2` (€24/h, cheaper)

- **4 Employees (`employees.json`)**:
  - `E1`: picking
  - `E2`: picking, labelling
  - `E3`: labelling, loading
  - `E4`: picking, loading

Edit `data/*.json` directly or modify and run `python data/make_data.py` to test custom scenarios.

---

## Scheduling Methods (`backend/engine.py`)

For every ready operation (whose predecessor operations in the order's NetworkX `DiGraph` are complete), each eligible station computes its **earliest feasible slot** where both the station and a skilled employee are simultaneously free.

### 1. Cheapest Bid (`cheapest`)
- **Type**: Greedy decentralized auction.
- **Task selection**: Picks the most urgent ready operation sorted by `(due_min_after_0800, op_id)`.
- **Bid scoring**: $\text{score} = \text{cost}$ (EUR).
- **Behavior**: Minimizes direct station operating cost without considering completion time or downstream delays.

### 2. Contract Net (`contract_net`)
- **Type**: Decentralized Contract Net Protocol (CNP).
- **Task selection**: Picks the most urgent ready operation sorted by `(due_min_after_0800, op_id)`.
- **Bid scoring**: $\text{score} = \text{cost} + \text{end\_time}$ (minutes after 08:00).
- **Behavior**: Balances monetary cost against finish time so faster stations win when queues build up.

### 3. Regret Auction (`regret`)
- **Type**: Decentralized look-ahead multi-agent auction (default method).
- **Task selection**: Evaluates bids for **all** ready operations simultaneously and selects the operation that would lose the most if denied its best bid:
  $$\text{regret}(o) = \text{weight}(o) \times \big(\text{score}_{\text{2nd best}}(o) - \text{score}_{\text{best}}(o)\big)$$
- **Bid scoring**: Uses the Contract Net score ($\text{cost} + \text{end\_time}$).
- **Behavior**: Protects high-priority orders and bottleneck-sensitive tasks from being pushed onto slow/expensive fallback slots.

### 4. CP-SAT Central (`cpsat`)
- **Type**: Centralized Constraint Programming using Google OR-Tools (`CpModel` / `CpSolver`, 30s time limit, 8 workers).
- **Constraints**:
  - Exactly one station and one skilled employee assigned per operation.
  - Precedence constraints ($S_b \ge E_a$) along each order's route.
  - `NoOverlap` interval constraints on every station and every employee.
- **Objective**: Minimizes:
  $$400 \sum_{p} w_p T_p + 100 \cdot \text{makespan} + \sum_{(o,m)} \lfloor 100 \cdot \text{cost}(o, m) \rfloor \cdot x_{o,m}$$
  where $T_p = \max(0, E_{\text{last}(p)} - \text{due}_p)$ is order tardiness.

---

## Disruption & Outage Rescheduling

When a station outage (`down_station`, `down_from`) is triggered:
1. Operations that started before `down_from`—except any operation still running on the failed station past `down_from`—are **frozen** (`start`, `machine`, `employee` locked).
2. All remaining operations are rescheduled from `t >= down_from` without using `down_station`, using CP-SAT with a **stability penalty** (`stability = 2`):
   $$+ \sum_{o \notin \text{frozen}} 100 \cdot \text{stability} \cdot |S_o - S_o^{\text{prev}}|$$
   to keep the revised plan as close as possible to the original schedule.

---

## Validation & KPIs

Every returned schedule is checked by `validate()` for:
- Employee skill match and exact station duration
- Order precedence compliance
- Zero station or employee time overlaps
- Zero usage of a failed station after `down_from`

The `kpis()` function computes:
- **Finishes (`makespan`)**: Completion time of the last operation (displayed as `HH:MM` from 08:00).
- **Cost (`cost`)**: Total station operating cost in EUR.
- **Late orders (`late_orders`)** & **Late minutes (`late_minutes`)**.
- **Composite Score (`Z`)**: $4 \sum_p w_p T_p + \text{cost} + \text{makespan}$ (lower is better).

---

## Getting Started

### 1. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Start the FastAPI backend (Terminal 1)

```bash
cd backend
uvicorn api:app --port 8000
```

Interactive Swagger API docs are available at **http://127.0.0.1:8000/docs**.

### 3. Start the Streamlit dashboard (Terminal 2, from project root)

```bash
streamlit run dashboard/app.py
```

The dashboard opens at **http://localhost:8501** (set `API_URL` if the backend runs on a different host/port).

---

## API Reference

### `GET /health`
Returns `{"status": "ok", "methods": [...]}` for liveness probes (e.g., SAP BTP Cloud Foundry).

### `POST /schedule`

**Request body:**
```json
{
  "method": "regret",
  "down_station": null,
  "down_from": 180,
  "stations": null,
  "employees": null,
  "orders": null,
  "horizon": 2000
}
```
- `method`: `"cheapest"` | `"contract_net"` | `"regret"` | `"cpsat"`
- `down_station`: `null` or station ID (e.g., `"PICK-1"`, `"LABEL-2"`, `"DOCK-1"`)
- `down_from`: Outage start in minutes after 08:00 (default `180` = 11:00)
- `stations`, `employees`, `orders`: Optional dynamic ERP payloads (defaults to `data/*.json` when omitted)
- `horizon`: Planning horizon in minutes (default `2000`)

**Response:**
- `plan`: List of scheduled operations (`op`, `machine`, `employee`, `start`, `end`, `cost`)
- `log`: Round-by-round auction bids and winning scores (empty for `cpsat` or outage rescheduling)
- `status`: `"heuristic"`, `"OPTIMAL"`, or `"FEASIBLE"`
- `kpis`: `{ makespan, cost, late_orders, late_minutes, Z }`
- `errors`: List of constraint violations (empty when valid)

---

## ERP Extensions

- **Odoo 18** ([extensions/odoo/retail_mas_scheduler/README.md](extensions/odoo/retail_mas_scheduler/README.md)): Installable Odoo 18 addon (`mrp`, `stock`, `hr_skills`, `maintenance`) that extracts open Manufacturing/Work Orders, Work Centers, and HR Skills, invokes `POST /schedule`, and writes scheduled dates and work centers back to `mrp.workorder`.
- **SAP S/4HANA & SAP BTP** ([extensions/sap/README.md](extensions/sap/README.md)): OData v2/v4 adapter (`sap_connector.py`) for `API_PRODUCTION_ORDER_2_SRV` and `API_WORK_CENTER_SRV`, plus `mta.yaml` and `xs-security.json` for SAP BTP Cloud Foundry deployment.
