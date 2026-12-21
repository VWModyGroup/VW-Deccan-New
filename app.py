import calendar, os, shutil
import pandas as pd
import streamlit as st

FILE = "VW_Service_Master_File.xlsx"
NOTES = "followups.csv"
CATS = ["PMS", "GR", "BP", "Inspection"]
NEED = ["VIN", "Model", "Vehicle No", "Service Date", "RO Number", "SA Name", "Service Location",
        "Service Type", "Mapped Category", "Customer Name", "Invoice Amount Inc Tax",
        "Date of Sale (Nadcon)", "KMS"]
st.set_page_config(page_title="UIO & Service Retention", layout="wide")

@st.cache_data
def load():
    df = pd.read_excel(FILE)
    df.columns = df.columns.str.strip()
    df["VIN"] = df["VIN"].str.strip().str.upper()
    df["Sold"] = pd.to_datetime(df["Date of Sale (Nadcon)"], errors="coerce", dayfirst=True)
    df["Year"] = df["Service Date"].dt.year
    df["Month"] = df["Service Date"].dt.month
    return df

page = st.sidebar.radio("Dashboard", [
    "📊 Executive Dashboard", "📊 Sales & Service Summary", "🧩 Cohort Matrix",
    "📈 Throughput Tracking", "🚨 Lost VIN & Action", "🔎 VIN Search", "✅ Data Quality",
    "⬆️ Data Upload", "🚨 Action Dashboard", "🚫 Lost VIN Details", "🛡️ SMP Tracking",
    "📞 Service Calling & Follow-Up"]).split(" ", 1)[1]
st.title(page)

if page == "Data Upload":
    f = st.file_uploader("New master file (same columns)", type="xlsx")
    if f and st.button("Replace master file"):
        missing = set(NEED) - {str(c).strip() for c in pd.read_excel(f, nrows=0).columns}
        if missing:
            st.error(f"Missing columns: {', '.join(missing)}")
        else:
            if os.path.exists(FILE):
                shutil.copy(FILE, "backup_" + FILE)
            with open(FILE, "wb") as out:
                out.write(f.getvalue())
            st.cache_data.clear()
            st.success("Updated. The previous file was saved as a backup.")
    st.stop()

df = load()
loc = st.sidebar.selectbox("Service Location", ["All", *sorted(df["Service Location"].unique())])
if loc != "All":
    df = df[df["Service Location"] == loc]
years = sorted(df["Year"].unique(), reverse=True)
year = st.sidebar.selectbox("Year", years, index=min(1, len(years) - 1))
last = int(df.loc[df["Year"] == year, "Month"].max())
months = st.sidebar.multiselect("Service months", list(range(1, 13)), list(range(1, last + 1)),
                                format_func=lambda m: calendar.month_abbr[m])
data = df[df["Month"].isin(months)]
cur, old = data[data["Year"] == year], data[data["Year"] == year - 1]

# one row per VIN: latest visit
latest = df.sort_values("Service Date").drop_duplicates("VIN", keep="last")
COLS = ["VIN", "Vehicle No", "Model", "Customer Name", "Service Date", "Service Location", "SA Name"]
lost = old[~old["VIN"].isin(cur["VIN"])].sort_values("Service Date").drop_duplicates("VIN", keep="last")
spend = old.groupby("VIN")["Invoice Amount Inc Tax"].sum()
lost = lost.assign(Spend=lost["VIN"].map(spend).round())
lost["Priority"] = pd.qcut(lost["Spend"].rank(method="first"), 3,
                           labels=["Low", "Medium", "High"]) if len(lost) >= 3 else "High"
lost = lost.sort_values("Spend", ascending=False)

def show(t, name):
    st.dataframe(t, hide_index=True)
    st.download_button("Download", t.to_csv(index=False), f"{name}.csv")

def growth(a, b):
    return f"{(a - b) / b:+.1%}" if b else None

def kpis(items):
    cols = st.columns(4)
    for i, (k, v) in enumerate(items.items()):
        cols[i % 4].metric(k, v)

if page == "Executive Dashboard":
    cohort = df[df["Sold"].dt.year == year]
    done = cohort[(cohort["Year"] == year) & cohort["Month"].isin(months)
                  & (cohort["Service Type"] != "PDI")]

    def summary(c, d):
        n, s = c["VIN"].nunique(), d["VIN"].nunique()
        return {"Sold VINs": n, "Serviced VINs": s,
                "Retention %": round(100 * s / n, 1) if n else 0,
                **{k: d.loc[d["Mapped Category"] == k, "VIN"].nunique() for k in CATS},
                "Not Reported": n - s}

    kpis(summary(cohort, done))
    rows = []
    for m, c in cohort.groupby(cohort["Sold"].dt.month):
        rows.append({"Sold Month": f"{calendar.month_abbr[int(m)]}-{year}",
                     **summary(c, done[done["VIN"].isin(c["VIN"])])})
    show(pd.DataFrame(rows), "cohort_months")

elif page == "Sales & Service Summary":
    by = st.selectbox("Group by", ["Model", "Service Location", "SA Name", "Mapped Category"])
    t = cur.groupby(by).agg(VINs=("VIN", "nunique"), Job_Cards=("RO Number", "nunique"),
                            Revenue=("Invoice Amount Inc Tax", "sum")).round()
    show(t.sort_values("Revenue", ascending=False).reset_index(), "summary")

elif page == "Cohort Matrix":
    st.caption("% of VINs sold in a year (row) that visited in a service year (column), PDI excluded.")
    s = df[df["Sold"].notna()]
    size = s.groupby(s["Sold"].dt.year)["VIN"].nunique()
    v = s[(s["Service Type"] != "PDI") & s["Month"].isin(months)]
    t = v.pivot_table(index=v["Sold"].dt.year, columns="Year", values="VIN", aggfunc="nunique")
    t = (t.div(size, axis=0) * 100).round(1)
    t.insert(0, "Sold VINs", size)
    st.dataframe(t)

elif page == "Throughput Tracking":
    pairs = {"Unique VINs": (cur, old)}
    for k in CATS:
        pairs[k] = (cur[cur["Mapped Category"] == k], old[old["Mapped Category"] == k])
    cols = st.columns(5)
    for col, (k, (a, b)) in zip(cols, pairs.items()):
        a, b = a["VIN"].nunique(), b["VIN"].nunique()
        col.metric(k, f"{a:,}", growth(a, b))
    t = data[data["Year"].isin([year - 1, year])].pivot_table(
        index="Month", columns="Year", values="VIN", aggfunc="nunique")
    t.index = [calendar.month_abbr[m] for m in t.index]
    t.columns = t.columns.astype(str)
    st.bar_chart(t, stack=False, sort=False)
    st.dataframe(t)

elif page == "Lost VIN & Action":
    st.metric(f"Serviced in {year - 1}, not in {year}", f"{len(lost):,}")
    action = {"High": "Manager call + pickup offer", "Medium": "Advisor call", "Low": "Message reminder"}
    show(lost[COLS + ["Spend", "Priority"]].assign(Action=lost["Priority"].map(action)), "lost_action")

elif page == "VIN Search":
    q = st.text_input("VIN or Vehicle No").strip().upper()
    if q:
        hit = df[df["VIN"].str.contains(q, regex=False) |
                 df["Vehicle No"].fillna("").str.upper().str.contains(q, regex=False)]
        show(hit.sort_values("Service Date", ascending=False)[COLS + ["Service Type", "KMS"]], "history")

elif page == "Data Quality":
    checks = {"Missing Vehicle No": df["Vehicle No"].isna(),
              "Missing Customer Name": df["Customer Name"].isna(),
              "Missing Service Type": df["Service Type"].isna(),
              "Missing / invalid sale date": df["Sold"].isna(),
              "VIN not 17 characters": df["VIN"].str.len() != 17,
              "KMS over 500,000": df["KMS"] > 500000,
              "Repeated rows": df.duplicated()}
    kpis({k: f"{int(v.sum()):,}" for k, v in checks.items()})
    pick = st.selectbox("Show rows for", list(checks))
    show(df.loc[checks[pick], COLS + ["KMS", "Date of Sale (Nadcon)"]].astype(str), "data_issues")

elif page == "Action Dashboard":
    kpis({k: f"{(lost['Priority'] == k).sum():,}" for k in ["High", "Medium", "Low"]})
    t = lost.groupby(["Service Location", "SA Name"]).agg(
        Lost_VINs=("VIN", "count"), Past_Spend=("Spend", "sum")).reset_index()
    show(t.sort_values("Lost_VINs", ascending=False), "action_by_advisor")

elif page == "Lost VIN Details":
    model = st.selectbox("Model", ["All", *sorted(lost["Model"].unique())])
    t = lost if model == "All" else lost[lost["Model"] == model]
    show(t[COLS + ["KMS", "Spend"]], "lost_details")

elif page == "SMP Tracking":
    st.info("The master file has no SMP (service package) data. Upload an Excel list with a VIN column.")
    f = st.file_uploader("SMP list", type="xlsx")
    if f:
        smp = pd.read_excel(f)
        smp.columns = smp.columns.str.strip()
        if "VIN" not in smp:
            st.error("No VIN column found.")
        else:
            smp["VIN"] = smp["VIN"].astype(str).str.strip().str.upper()
            t = smp.merge(latest[["VIN", "Model", "Customer Name", "Service Date"]],
                          on="VIN", how="left", suffixes=("", " (service)"))
            date = "Service Date (service)" if "Service Date" in smp else "Service Date"
            t["Due"] = (df["Service Date"].max() - t[date]).dt.days.gt(365) | t[date].isna()
            show(t, "smp")

else:  # Service Calling & Follow-Up
    t = lost[COLS + ["Priority"]].copy()
    saved = pd.read_csv(NOTES, dtype=str) if os.path.exists(NOTES) else pd.DataFrame(
        columns=["VIN", "Status", "Remarks"])
    t = t.merge(saved, on="VIN", how="left").fillna({"Status": "Pending", "Remarks": ""})
    edit = st.data_editor(t, hide_index=True, disabled=COLS + ["Priority"], column_config={
        "Status": st.column_config.SelectboxColumn(
            options=["Pending", "Called", "No answer", "Appointment booked", "Not interested"])})
    if st.button("Save follow-ups"):
        new = edit[(edit["Status"] != "Pending") | (edit["Remarks"].fillna("") != "")]
        keep = saved[~saved["VIN"].isin(edit["VIN"])]
        pd.concat([keep, new[["VIN", "Status", "Remarks"]]]).to_csv(NOTES, index=False)
        st.success("Saved")
