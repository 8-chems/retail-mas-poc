# SAP S/4HANA & SAP BTP Extension

Side-by-side extension connecting **SAP S/4HANA** (Production Orders / EWM Warehouse Tasks & Work Centers via OData) to the Retail MAS FastAPI backend, deployable on **SAP BTP Cloud Foundry**.

## Files

- `sap_connector.py`: OData client (`SAPODataClient`) with OAuth2/Basic auth + CSRF token handling, canonical mapper (`map_s4hana_to_mas`), and `PATCH` write-back to `API_PRODUCTION_ORDER_2_SRV`.
- `mta.yaml`: SAP BTP Multi-Target Application descriptor binding `xsuaa`, `destination`, and `connectivity` services.
- `xs-security.json`: XSUAA scope (`SchedulerRun`) and role template (`WarehousePlanner`).

## Quickstart (Local / On-Prem S/4HANA)

```bash
export SAP_ODATA_URL="https://my-s4hana-host:44300"
export SAP_USER="MAS_INTEGRATION"
export SAP_PASSWORD="***"
export MAS_API_URL="http://127.0.0.1:8000"

python extensions/sap/sap_connector.py --method regret --dry-run
```

## Deploy to SAP BTP Cloud Foundry

1. Build and deploy with the Cloud MTA Build Tool (`mbt`):
   ```bash
   cd extensions/sap
   mbt build -t ./mta_archives
   cf deploy mta_archives/retail-mas-sap-extension_1.0.0.mtar
   ```
2. Configure a BTP Destination pointing to your S/4HANA OData endpoint (or via SAP Cloud Connector for on-prem).
3. Wire SAP Event Mesh (Plant Maintenance breakdown events) to `POST /schedule` with `down_station` and `down_from` for automatic disruption rescheduling.
