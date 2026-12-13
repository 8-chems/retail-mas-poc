# Odoo 18 Extension — `retail_mas_scheduler`

This Odoo 18 add-on connects Odoo Manufacturing (`mrp`), Inventory (`stock`), HR Skills (`hr_skills`), and Maintenance (`maintenance`) to the Retail MAS FastAPI backend.

## Setup

1. Copy `extensions/odoo/retail_mas_scheduler` into your Odoo 18 `addons_path`.
2. Restart Odoo and update the Apps list, then install **Retail MAS Replenishment Scheduler**.
3. Configure System Parameters (**Settings → Technical → Parameters → System Parameters**):
   - `retail_mas.api_url`: URL of the FastAPI backend (default `http://127.0.0.1:8000`).
   - `retail_mas.auto_reschedule`: Set to `True` to automatically trigger outage rescheduling when a `maintenance.request` stage changes.
4. Open **Manufacturing → Planning → MAS Scheduler**, choose a decision method (`cheapest`, `contract_net`, `regret`, or `cpsat`), and click **Run MAS Scheduler**.
