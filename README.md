# Retail replenishment multi-agent PoC
Synthetic data: 5 store orders, 14 tasks, 6 stations, 4 employees.

    python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cd backend && uvicorn api:app --port 8000           # terminal 1
    streamlit run dashboard/app.py                      # terminal 2, from the project root

API docs: http://127.0.0.1:8000/docs. Edit data/*.json to try your own case.
