import json
from datetime import datetime, time, timedelta
import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class RetailMasScheduler(models.TransientModel):
    _name = "retail.mas.scheduler"
    _description = "Retail MAS Scheduling Wizard"

    method = fields.Selection(
        [
            ("cheapest", "Cheapest Bid"),
            ("contract_net", "Contract Net"),
            ("regret", "Regret Auction"),
            ("cpsat", "CP-SAT (Central)"),
        ],
        string="Decision Method",
        default="regret",
        required=True,
    )
    shift_start = fields.Datetime(
        string="Shift Start (t=0)",
        default=lambda self: datetime.combine(fields.Date.context_today(self), time(8, 0)),
        required=True,
    )
    down_station_id = fields.Many2one(
        "mrp.workcenter",
        string="Station Outage (Optional)",
        help="Simulate or handle an outage on this workcenter.",
    )
    down_from = fields.Integer(
        string="Outage Starts (min after shift start)",
        default=180,
    )
    last_result = fields.Text(string="Last Schedule Summary", readonly=True)

    def _get_api_url(self):
        return (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("retail_mas.api_url", "http://127.0.0.1:8000")
            .rstrip("/")
        )

    def _workcenter_code(self, wc):
        return wc.code or wc.name

    def _build_payload(self):
        workcenters = self.env["mrp.workcenter"].search([("active", "=", True)])
        if not workcenters:
            raise UserError(_("No active Work Centers found in Odoo."))

        stations = {}
        wc_by_code = {}
        for wc in workcenters:
            code = self._workcenter_code(wc)
            process = (wc.tag_ids[:1].name if hasattr(wc, "tag_ids") and wc.tag_ids else wc.name).lower()
            stations[code] = {
                "process": process,
                "eur_per_hour": float(wc.costs_hour or 30.0),
            }
            wc_by_code[code] = wc

        employees = {}
        for emp in self.env["hr.employee"].search([("active", "=", True)]):
            skills = [s.skill_id.name.lower() for s in emp.employee_skill_ids]
            if skills:
                employees[emp.name] = skills
        if not employees:
            raise UserError(_("No employees with HR Skills found. Assign skills matching workcenter processes."))

        productions = self.env["mrp.production"].search(
            [("state", "in", ("confirmed", "progress", "to_close"))]
        )
        if not productions:
            raise UserError(_("No open Manufacturing Orders found to schedule."))

        orders = []
        wo_map = {}
        for mo in productions:
            due_dt = mo.date_deadline or (self.shift_start + timedelta(hours=8))
            due_min = max(0, int((due_dt - self.shift_start).total_seconds() // 60))
            ops = []
            for wo in mo.workorder_ids.sorted("sequence"):
                if wo.state in ("done", "cancel"):
                    continue
                op_id = f"WO{wo.id}"
                primary_wc = wo.workcenter_id
                primary_code = self._workcenter_code(primary_wc)
                process = stations.get(primary_code, {}).get("process", primary_wc.name.lower())
                minutes = {}
                for code, st in stations.items():
                    if st["process"] == process:
                        dur = int(round(wo.duration_expected or 60))
                        minutes[code] = max(1, dur)
                if not minutes:
                    minutes[primary_code] = max(1, int(round(wo.duration_expected or 60)))
                ops.append({"id": op_id, "process": process, "minutes": minutes})
                wo_map[op_id] = wo
            if ops:
                orders.append(
                    {
                        "id": mo.name,
                        "customer": mo.origin or mo.name,
                        "due_min_after_0800": due_min,
                        "weight": int(mo.priority or 1) + 1,
                        "operations": ops,
                    }
                )

        if not orders:
            raise UserError(_("No pending Work Orders found on open Manufacturing Orders."))

        return {
            "method": self.method,
            "down_station": self._workcenter_code(self.down_station_id) if self.down_station_id else None,
            "down_from": self.down_from,
            "stations": stations,
            "employees": employees,
            "orders": orders,
        }, wo_map, wc_by_code

    def action_schedule(self):
        self.ensure_one()
        payload, wo_map, wc_by_code = self._build_payload()
        try:
            resp = requests.post(f"{self._get_api_url()}/schedule", json=payload, timeout=60)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as exc:
            raise UserError(_("MAS API request failed: %s") % exc) from exc

        if data.get("errors"):
            raise UserError(_("Schedule validation errors: %s") % ", ".join(data["errors"]))

        for item in data.get("plan", []):
            wo = wo_map.get(item["op"])
            if not wo:
                continue
            vals = {
                "date_start": self.shift_start + timedelta(minutes=item["start"]),
                "date_finished": self.shift_start + timedelta(minutes=item["end"]),
            }
            target_wc = wc_by_code.get(item["machine"])
            if target_wc:
                vals["workcenter_id"] = target_wc.id
            wo.write(vals)

        self.last_result = json.dumps(
            {"status": data.get("status"), "kpis": data.get("kpis")},
            indent=2,
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("MAS Schedule Applied"),
                "message": _("Scheduled %d work orders (Z=%s, cost=%s EUR).")
                % (len(data.get("plan", [])), data["kpis"]["Z"], data["kpis"]["cost"]),
                "type": "success",
                "sticky": False,
            },
        }


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    def write(self, vals):
        res = super().write(vals)
        auto = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("retail_mas.auto_reschedule", "False")
            == "True"
        )
        if auto and vals.get("stage_id"):
            for req in self:
                if hasattr(req, "workcenter_id") and req.workcenter_id:
                    wiz = self.env["retail.mas.scheduler"].create(
                        {
                            "method": "regret",
                            "down_station_id": req.workcenter_id.id,
                            "down_from": 180,
                        }
                    )
                    wiz.action_schedule()
        return res
