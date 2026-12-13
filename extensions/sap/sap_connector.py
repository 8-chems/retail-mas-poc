"""SAP S/4HANA (OData v2/v4) side-by-side adapter for the Retail MAS Scheduler."""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta, timezone
import os
import re
import requests


def _parse_sap_date(value: str | None, fallback: datetime) -> datetime:
    if not value:
        return fallback
    m = re.match(r"/Date\((\d+)\)/", value)
    if m:
        return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).replace(tzinfo=None)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


class SAPODataClient:
    """Minimal SAP S/4HANA OData client supporting OAuth2 (BTP) or Basic auth + CSRF tokens."""

    def __init__(
        self,
        base_url: str,
        username: str | None = None,
        password: str | None = None,
        oauth_token: str | None = None,
        sap_client: str = "100",
    ):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json", "sap-client": sap_client})
        if oauth_token:
            self.session.headers["Authorization"] = f"Bearer {oauth_token}"
        elif username and password:
            self.session.auth = (username, password)

    def get_json(self, path: str, params: dict | None = None) -> dict:
        r = self.session.get(f"{self.base_url}{path}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def _fetch_csrf(self, path: str) -> str:
        r = self.session.get(
            f"{self.base_url}{path}",
            headers={"X-CSRF-Token": "Fetch"},
            timeout=30,
        )
        r.raise_for_status()
        return r.headers.get("X-CSRF-Token", "")

    def patch_json(self, path: str, payload: dict) -> None:
        token = self._fetch_csrf(path)
        r = self.session.patch(
            f"{self.base_url}{path}",
            json=payload,
            headers={"X-CSRF-Token": token, "Content-Type": "application/json"},
            timeout=30,
        )
        r.raise_for_status()


def map_s4hana_to_mas(
    sap_orders: list[dict],
    sap_workcenters: list[dict],
    sap_employees: dict[str, list[str]],
    shift_start: datetime,
) -> dict:
    """Convert SAP S/4HANA Production Orders and Work Centers to MAS API payload."""
    stations: dict[str, dict] = {}
    for wc in sap_workcenters:
        code = wc["WorkCenter"]
        process = (wc.get("WorkCenterCategoryCode") or wc.get("WorkCenterText") or "picking").lower()
        stations[code] = {
            "process": process,
            "eur_per_hour": float(wc.get("CostRatePerHour") or 35.0),
        }

    orders: list[dict] = []
    for po in sap_orders:
        po_id = po["ManufacturingOrder"]
        due_dt = _parse_sap_date(po.get("MfgOrderScheduledEndDate"), shift_start + timedelta(hours=8))
        due_min = max(0, int((due_dt - shift_start).total_seconds() // 60))
        ops = []
        for op in po.get("to_ProductionOrderOperation", {}).get("results", []):
            wc_code = op.get("WorkCenter") or next(iter(stations))
            process = stations.get(wc_code, {}).get("process", "picking")
            dur = max(1, int(round(float(op.get("OpPlannedTotalDuration") or 60))))
            minutes = {c: dur for c, s in stations.items() if s["process"] == process} or {wc_code: dur}
            ops.append(
                {
                    "id": f"{po_id}_{op['ManufacturingOrderOperation']}",
                    "process": process,
                    "minutes": minutes,
                }
            )
        if ops:
            orders.append(
                {
                    "id": po_id,
                    "customer": po.get("CustomerName") or po.get("Material") or po_id,
                    "due_min_after_0800": due_min,
                    "weight": int(po.get("OrderPriority") or 1),
                    "operations": ops,
                }
            )

    return {"stations": stations, "employees": sap_employees, "orders": orders}


def run_sap_sync(
    sap: SAPODataClient,
    mas_api_url: str,
    sap_employees: dict[str, list[str]],
    method: str = "regret",
    down_station: str | None = None,
    down_from: int = 180,
    dry_run: bool = False,
) -> dict:
    shift_start = datetime.combine(datetime.now().date(), time(8, 0))
    po_res = sap.get_json(
        "/sap/opu/odata/sap/API_PRODUCTION_ORDER_2_SRV/A_ProductionOrder_2",
        params={"$expand": "to_ProductionOrderOperation", "$top": "50"},
    )
    wc_res = sap.get_json(
        "/sap/opu/odata/sap/API_WORK_CENTER_SRV/A_WorkCenter",
        params={"$top": "50"},
    )
    payload = map_s4hana_to_mas(
        po_res.get("d", {}).get("results", []),
        wc_res.get("d", {}).get("results", []),
        sap_employees,
        shift_start,
    )
    payload.update({"method": method, "down_station": down_station, "down_from": down_from})

    r = requests.post(f"{mas_api_url.rstrip('/')}/schedule", json=payload, timeout=60)
    r.raise_for_status()
    result = r.json()

    if not dry_run and not result.get("errors"):
        for item in result.get("plan", []):
            po_id, op_no = item["op"].split("_", 1)
            start_dt = (shift_start + timedelta(minutes=item["start"])).strftime("%Y-%m-%dT%H:%M:%S")
            end_dt = (shift_start + timedelta(minutes=item["end"])).strftime("%Y-%m-%dT%H:%M:%S")
            sap.patch_json(
                f"/sap/opu/odata/sap/API_PRODUCTION_ORDER_2_SRV/A_ProductionOrderOperation_2(ManufacturingOrder='{po_id}',ManufacturingOrderOperation='{op_no}')",
                {
                    "WorkCenter": item["machine"],
                    "OpErlstSchedldExecStrtDte": start_dt,
                    "OpErlstSchedldExecEndDte": end_dt,
                },
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SAP S/4HANA -> Retail MAS Scheduler")
    parser.add_argument("--method", default="regret", choices=["cheapest", "contract_net", "regret", "cpsat"])
    parser.add_argument("--down-station", default=None)
    parser.add_argument("--down-from", type=int, default=180)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    client = SAPODataClient(
        base_url=os.environ["SAP_ODATA_URL"],
        username=os.getenv("SAP_USER"),
        password=os.getenv("SAP_PASSWORD"),
        oauth_token=os.getenv("SAP_OAUTH_TOKEN"),
        sap_client=os.getenv("SAP_CLIENT", "100"),
    )
    default_skills = {"E1": ["picking"], "E2": ["picking", "labelling"], "E3": ["labelling", "loading"], "E4": ["picking", "loading"]}
    out = run_sap_sync(
        client,
        os.getenv("MAS_API_URL", "http://127.0.0.1:8000"),
        default_skills,
        method=args.method,
        down_station=args.down_station,
        down_from=args.down_from,
        dry_run=args.dry_run,
    )
    print(out["status"], out["kpis"])
