{
    "name": "Retail MAS Replenishment Scheduler",
    "version": "18.0.1.0.0",
    "category": "Manufacturing/Manufacturing",
    "summary": "Multi-agent auction and CP-SAT scheduling extension for Odoo 18",
    "description": """
Integrates the Retail Replenishment Multi-Agent System (Cheapest, Contract Net,
Regret Auction, and OR-Tools CP-SAT) with Odoo 18 Manufacturing (MRP),
Inventory, HR Skills, and Maintenance.
    """,
    "author": "Retail MAS PoC",
    "license": "LGPL-3",
    "depends": ["mrp", "stock", "hr_skills", "maintenance"],
    "data": [
        "security/ir.model.access.csv",
        "views/mas_scheduler_views.xml",
    ],
    "installable": True,
    "application": False,
}
