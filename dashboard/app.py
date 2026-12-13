import os
import pandas as pd, plotly.express as px, requests, streamlit as st

API = os.getenv("API_URL", "http://127.0.0.1:8000")
NAMES = {"cheapest": "Cheapest bid", "contract_net": "Contract Net", "regret": "Regret auction", "cpsat": "CP-SAT (central)"}
clock = lambda m: pd.Timestamp("2026-01-05 08:00") + pd.Timedelta(minutes=m)
hhmm = lambda m: clock(m).strftime("%H:%M")

st.set_page_config(page_title="Store replenishment control", layout="wide")
st.title("Store replenishment: who prepares what, and when?")
method = st.sidebar.radio("Decision method", list(NAMES), format_func=NAMES.get, index=2)
down = st.sidebar.selectbox("Station outage", [None, "PICK-1", "PICK-2", "LABEL-1", "LABEL-2", "DOCK-1", "DOCK-2"])
at = st.sidebar.slider("Outage starts (minutes after 08:00)", 0, 480, 180, 15)

def call(m, d=None):
    r = requests.post(f"{API}/schedule", json=dict(method=m, down_station=d, down_from=at), timeout=90)
    r.raise_for_status()
    return r.json()

res = call(method, down)
k = res["kpis"]
for col, (label, v) in zip(st.columns(5), [("Finishes", hhmm(k["makespan"])), ("Cost (EUR)", k["cost"]),
        ("Late orders", k["late_orders"]), ("Late minutes", k["late_minutes"]), ("Score Z", k["Z"])]):
    col.metric(label, v)
if res["errors"]:
    st.error(res["errors"])
df = pd.DataFrame(res["plan"])
df["order"] = "P" + df.op.str[1]
df["from"], df["to"] = df.start.map(clock), df.end.map(clock)
fig = px.timeline(df, x_start="from", x_end="to", y="machine", color="order", text="op", hover_data=["employee", "cost"])
fig.update_yaxes(categoryorder="category descending", title=None)
st.plotly_chart(fig, use_container_width=True)
if res["log"]:
    st.subheader("Bidding monitor")
    i = st.slider("Auction round", 1, len(res["log"]), 1)
    rnd = res["log"][i - 1]
    st.write(f"Task **{rnd['op']}** goes to **{rnd['winner']}** (lowest score).")
    b = pd.DataFrame(rnd["bids"])
    b["start"], b["end"] = b.start.map(hhmm), b.end.map(hhmm)
    st.dataframe(b[["machine", "employee", "start", "end", "cost", "score"]], hide_index=True)
if st.button("Compare all methods"):
    st.dataframe(pd.DataFrame({NAMES[m]: call(m, down)["kpis"] for m in NAMES}).T)
