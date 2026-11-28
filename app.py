"""
US Natural Gas Storage Dashboard
--------------------------------
Question: Is the US gas market tight or loose, and how does price behave with it?

Data sources:
  - Storage: EIA Open Data (weekly Lower-48 working gas in storage, Bcf)
  - Price:   Yahoo Finance, NG=F (front-month Henry Hub futures, continuous series)

Run:  python -m streamlit run app.py
"""

import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import statsmodels.api as sm
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="US Natural Gas Storage", page_icon="🔥", layout="wide")


# ----------------------------------------------------------------------------
# 1) Data loading
# ----------------------------------------------------------------------------
def get_api_key():
    """Look for the EIA key in env var, then Streamlit secrets, then sidebar."""
    key = os.environ.get("EIA_API_KEY")
    if not key:
        try:
            key = st.secrets["EIA_API_KEY"]
        except Exception:
            key = None
    if not key:
        key = st.sidebar.text_input("EIA API Key", type="password")
    return key


@st.cache_data(ttl=6 * 3600, show_spinner="Loading storage data from EIA...")
def load_storage(api_key):
    url = "https://api.eia.gov/v2/natural-gas/stor/wkly/data/"
    params = {
        "api_key": api_key,
        "frequency": "weekly",
        "data[0]": "value",
        "facets[series][]": "NW2_EPG0_SWO_R48_BCF",
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "length": 5000,
    }
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    data = r.json()["response"]["data"]

    df = pd.DataFrame(data)[["period", "value"]]
    df["period"] = pd.to_datetime(df["period"]).astype("datetime64[ns]")
    df["value"] = df["value"].astype(float)
    df = df.rename(columns={"period": "date", "value": "storage_bcf"})
    df = df.sort_values("date").reset_index(drop=True)

    df["year"] = df["date"].dt.year
    df["week"] = df["date"].dt.isocalendar().week.astype(int)
    df["chg"] = df["storage_bcf"].diff()  # weekly net injection (+) / withdrawal (-)
    return df


@st.cache_data(ttl=3600, show_spinner="Loading prices from Yahoo Finance...")
def load_price():
    raw = yf.download("NG=F", start="2010-01-01", progress=False, auto_adjust=False)
    close = raw["Close"]
    if isinstance(close, pd.DataFrame):  # newer yfinance may return a 1-col frame
        close = close.iloc[:, 0]
    df = close.reset_index()
    df.columns = ["date", "price"]
    df["date"] = pd.to_datetime(df["date"]).astype("datetime64[ns]")
    return df.dropna().sort_values("date").reset_index(drop=True)


# ----------------------------------------------------------------------------
# 2) Analysis helpers
# ----------------------------------------------------------------------------
def five_year_stats(storage, year):
    """Per-week stats over the 5 full years before `year`."""
    hist = storage[(storage["year"] >= year - 5) & (storage["year"] < year)]
    return (
        hist.groupby("week")
        .agg(
            avg_5y=("storage_bcf", "mean"),
            min_5y=("storage_bcf", "min"),
            max_5y=("storage_bcf", "max"),
            avg_chg_5y=("chg", "mean"),
        )
        .reset_index()
    )


def build_analysis(storage, price):
    """Storage deviation vs the prior 5-year average for every year, merged with price."""
    frames = []
    for y in range(int(storage["year"].min()) + 5, int(storage["year"].max()) + 1):
        stats = five_year_stats(storage, y)[["week", "avg_5y"]]
        cur = storage[storage["year"] == y].merge(stats, on="week", how="left")
        frames.append(cur)
    dev = pd.concat(frames, ignore_index=True)
    dev["diff_pct"] = (dev["storage_bcf"] - dev["avg_5y"]) / dev["avg_5y"] * 100
    dev = dev.dropna(subset=["diff_pct"]).sort_values("date")

    out = pd.merge_asof(dev, price, on="date", direction="backward")
    return out.dropna(subset=["price"]).reset_index(drop=True)


def fit_ols(df):
    """OLS with HAC (Newey-West) errors to account for autocorrelation."""
    X = sm.add_constant(df["diff_pct"])
    return sm.OLS(df["price"], X).fit(cov_type="HAC", cov_kwds={"maxlags": 4})


# ----------------------------------------------------------------------------
# 3) Load everything
# ----------------------------------------------------------------------------
st.title("🔥 US Natural Gas Storage Dashboard")
st.caption("Is the market tight or loose, and how does Henry Hub price respond?")

api_key = get_api_key()
if not api_key:
    st.info("Enter your EIA API key in the sidebar to start "
            "(free at eia.gov/opendata).")
    st.stop()

try:
    storage = load_storage(api_key)
except Exception as e:
    st.error(f"Could not load EIA data: {e}")
    st.stop()

try:
    price = load_price()
except Exception as e:
    st.error(f"Could not load price data: {e}")
    st.stop()

analysis = build_analysis(storage, price)

latest = storage.iloc[-1]
cur_year = int(latest["year"])
cur_week = int(latest["week"])

stats_now = five_year_stats(storage, cur_year)
cur = storage[storage["year"] == cur_year].merge(stats_now, on="week", how="left")
cur["diff_bcf"] = cur["storage_bcf"] - cur["avg_5y"]
cur["diff_pct"] = cur["diff_bcf"] / cur["avg_5y"] * 100
last_row = cur.iloc[-1]

# Same week last year
prev_year = storage[(storage["year"] == cur_year - 1) & (storage["week"] == cur_week)]
ly_val = prev_year["storage_bcf"].iloc[0] if len(prev_year) else None
diff_ly_pct = (last_row["storage_bcf"] - ly_val) / ly_val * 100 if ly_val else None

last_price = price.iloc[-1]
price_prev = price.iloc[-2]["price"] if len(price) > 1 else last_price["price"]

# ----------------------------------------------------------------------------
# 4) Summary cards
# ----------------------------------------------------------------------------
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Storage (Bcf)", f"{latest['storage_bcf']:,.0f}",
          help=f"Week ending {latest['date'].date()}")
c2.metric("Weekly change (Bcf)", f"{latest['chg']:+,.0f}",
          delta=f"{latest['chg'] - last_row['avg_chg_5y']:+,.0f} vs 5-yr avg",
          help="Net injection (+) or withdrawal (-). Delta compares with the "
               "5-year average change for the same week.")
c3.metric("vs 5-yr avg", f"{last_row['diff_pct']:+.1f}%",
          delta=f"{last_row['diff_bcf']:+,.0f} Bcf", delta_color="off")
if diff_ly_pct is not None:
    c4.metric("vs last year", f"{diff_ly_pct:+.1f}%",
              delta=f"{last_row['storage_bcf'] - ly_val:+,.0f} Bcf", delta_color="off")
c5.metric("Henry Hub ($/MMBtu)", f"{last_price['price']:.3f}",
          delta=f"{last_price['price'] - price_prev:+.3f} d/d",
          help=f"Front-month futures, {last_price['date'].date()}")

# Auto-generated read
if last_row["diff_pct"] > 0:
    side, bias = "above", "bearish (downward) pressure"
else:
    side, bias = "below", "bullish (upward) pressure"

RECENT_FROM = 2020  # the summary uses the post-2020 relationship (most recent regime)
recent_df = analysis[analysis["year"] >= RECENT_FROM]
m_recent = fit_ols(recent_df)
beta = m_recent.params["diff_pct"]
summary = (
    f"As of the week ending **{latest['date'].date()}**, working gas in storage is "
    f"**{abs(last_row['diff_pct']):.1f}% {side}** the 5-year average "
    f"({last_row['diff_bcf']:+,.0f} Bcf). Historically this points to {bias} on price: "
    f"since {RECENT_FROM}, each +1% of surplus has been associated with about "
    f"**{beta * 100:+.1f} cents** on the front-month price "
    f"(R² = {m_recent.rsquared:.2f}). "
    f"This period includes the 2021-2022 energy crisis, which may inflate the effect, "
    f"and weather, production and LNG exports also matter."
)
st.info(summary)

# ----------------------------------------------------------------------------
# 5) Tabs
# ----------------------------------------------------------------------------
tab1, tab2, tab3, tab4 = st.tabs(
    ["📈 Storage vs 5-Yr Range", "🔗 Storage vs Price", "🗓️ Price Seasonality", "📝 Method & Limits"]
)

# ---- Tab 1: classic chart + weekly change -----------------------------------
with tab1:
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=stats_now["week"], y=stats_now["max_5y"],
                             line=dict(width=0), showlegend=False, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=stats_now["week"], y=stats_now["min_5y"],
                             fill="tonexty", fillcolor="rgba(150,150,150,0.25)",
                             line=dict(width=0), name="5-Year Range"))
    fig.add_trace(go.Scatter(x=stats_now["week"], y=stats_now["avg_5y"],
                             line=dict(color="gray", dash="dash"), name="5-Year Avg"))
    if ly_val is not None:
        ly = storage[storage["year"] == cur_year - 1]
        fig.add_trace(go.Scatter(x=ly["week"], y=ly["storage_bcf"],
                                 line=dict(color="royalblue", width=1.5, dash="dot"),
                                 name=str(cur_year - 1)))
    fig.add_trace(go.Scatter(x=cur["week"], y=cur["storage_bcf"],
                             line=dict(color="crimson", width=3), name=str(cur_year)))
    fig.update_layout(
        title="US Natural Gas Storage vs 5-Year Range",
        xaxis_title="Week of Year", yaxis_title="Bcf",
        template="plotly_white", legend=dict(orientation="h", y=-0.2), height=480,
    )
    st.plotly_chart(fig, width="stretch")

    st.subheader("Weekly injection / withdrawal vs 5-year average")
    recent = cur.tail(12)
    fig2 = go.Figure()
    fig2.add_bar(x=recent["date"], y=recent["chg"], name=str(cur_year),
                 marker_color="crimson")
    fig2.add_bar(x=recent["date"], y=recent["avg_chg_5y"], name="5-Year Avg",
                 marker_color="lightgray")
    fig2.update_layout(barmode="group", template="plotly_white",
                       yaxis_title="Bcf / week", height=380,
                       legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig2, width="stretch")
    st.caption("Injections above the average (or withdrawals below it) loosen the market; "
               "the opposite tightens it.")

# ---- Tab 2: scatter + regression --------------------------------------------
with tab2:
    split_year = st.selectbox("Split the sample at year", [2018, 2019, 2020, 2021], index=2)

    fig3 = px.scatter(
        analysis, x="diff_pct", y="price", color="year",
        trendline="ols", color_continuous_scale="Plasma",
        labels={"diff_pct": "Storage vs 5-Yr Avg (%)",
                "price": "Henry Hub ($/MMBtu)", "year": "Year"},
        title="Storage Surplus/Deficit vs Natural Gas Price",
        template="plotly_white", height=500,
    )
    st.plotly_chart(fig3, width="stretch")

    rows = []
    for name, sub in [
        ("Full sample", analysis),
        (f"2015-{split_year - 1}", analysis[analysis["year"] < split_year]),
        (f"{split_year}-{cur_year}", analysis[analysis["year"] >= split_year]),
    ]:
        m = fit_ols(sub)
        rows.append({
            "Period": name,
            "Observations": len(sub),
            "Coef (USD per +1% surplus)": round(m.params["diff_pct"], 4),
            "p-value (HAC)": round(m.pvalues["diff_pct"], 4),
            "R²": round(m.rsquared, 3),
        })
    st.subheader("Regression results (HAC standard errors)")
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption("The sensitivity of price to storage surplus changes between periods. "
               "The later period includes extreme events (2021-2022 energy crisis) that "
               "can inflate the effect.")

# ---- Tab 3: seasonality -------------------------------------------------------
with tab3:
    n_years = st.slider("Full years to average", 3, 15, 10)
    p = price.copy()
    p["year"] = p["date"].dt.year
    p["month"] = p["date"].dt.month
    # Full years only (the current year is incomplete and would bias the averages)
    p = p[(p["year"] >= cur_year - n_years) & (p["year"] < cur_year)]
    # Each price relative to its own year's average, so different price regimes
    # (e.g. $2 in 2020 vs $6+ in 2022) don't swamp the seasonal pattern.
    p["rel"] = (p["price"] / p.groupby("year")["price"].transform("mean") - 1) * 100
    monthly = p.groupby("month")["rel"].mean().reset_index()
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly["Month"] = monthly["month"].map(lambda m: month_names[m - 1])
    monthly["sign"] = monthly["rel"].apply(lambda v: "Above year avg" if v >= 0 else "Below year avg")

    fig4 = px.bar(
        monthly, x="Month", y="rel", color="sign",
        color_discrete_map={"Above year avg": "crimson", "Below year avg": "royalblue"},
        template="plotly_white", height=450,
        labels={"rel": "Price vs. that year's average (%)", "sign": ""},
        title=f"Seasonal Price Pattern: Henry Hub vs Annual Average "
              f"({cur_year - n_years}-{cur_year - 1})",
    )
    fig4.update_xaxes(categoryorder="array", categoryarray=month_names)
    fig4.update_layout(legend=dict(orientation="h", y=-0.2))
    st.plotly_chart(fig4, width="stretch")
    st.caption("Each month's price is divided by its own year's average, then averaged "
               "across years. Positive means the month is typically pricier than the "
               "year as a whole. It is a rough seasonal tendency, not a forecast.")

# ---- Tab 4: method & limits ---------------------------------------------------
with tab4:
    st.markdown(
        """
### Method
- **Storage**: weekly Lower-48 working gas (EIA). For each week, the 5-year average,
  minimum and maximum use the 5 full years before the current year.
- **Deviation**: `(storage - 5yr avg) / 5yr avg * 100`.
- **Price**: Yahoo Finance `NG=F` (front-month futures). Each storage date is matched
  to the latest price on or before that date (`merge_asof`).
- **Regression**: price level on storage deviation, OLS with HAC (Newey-West, 4 lags)
  standard errors.

### Limitations
- `NG=F` is a continuous front-month series; it has small jumps when contracts roll.
- Prices and storage deviations are autocorrelated, so a single regression on levels
  overstates precision. HAC errors reduce, but do not remove, this problem.
- Storage is one driver among many: weather (HDD/CDD), production, LNG exports,
  and geopolitical shocks are not modelled here.
- The relationship is not stable over time (see the split-sample results).

### Next steps
- Add weather data (NOAA HDD/CDD) and LNG feedgas flows.
- Model weekly price **changes** against storage **surprises** instead of price levels.
        """
    )
