"""Tech stock dashboard. Run with: streamlit run app.py"""
import base64
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

HERE = Path(__file__).parent
COMMODITIES = {
    "Gold": "https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv",
    "Brent oil": "https://raw.githubusercontent.com/datasets/oil-prices/main/data/brent-monthly.csv",
}
PERIODS = {
    "1M": pd.DateOffset(months=1), "3M": pd.DateOffset(months=3),
    "6M": pd.DateOffset(months=6), "YTD": None,
    "1Y": pd.DateOffset(years=1), "5Y": pd.DateOffset(years=5), "Max": None,
}
# The NVDA text in Info.xlsx describes a screen reader, not the company
ABOUT_FIXES = {
    "NVDA": "NVIDIA Corporation is an American technology company headquartered in "
            "Santa Clara, California. It designs graphics processors and computing "
            "platforms used in gaming, data centres and artificial intelligence.",
}

st.set_page_config(page_title="Tech Stock Dashboard", layout="wide")

# Soft card background. See-through greys work in both light and dark mode.
st.markdown("""<style>
.block-container { background: linear-gradient(rgba(128,128,128,.10), rgba(128,128,128,.02));
    border-radius: 36px; box-shadow: 0 4px 18px rgba(0,0,0,.35); max-width: 1200px;
    margin-top: 3.5rem; margin-bottom: 1.5rem; padding: 1.5rem 2rem 2rem; }
</style>""", unsafe_allow_html=True)


def icon(filename, label):
    """An SVG file from the repo as a Markdown label with its icon."""
    path = HERE / filename
    if not path.exists():
        return label
    # Grey instead of black, so the icon shows on light and dark backgrounds
    svg = path.read_bytes().replace(b"#000000", b"#808a94")
    data = base64.b64encode(svg).decode()
    return f"![{label}](data:image/svg+xml;base64,{data}) {label}"


@st.cache_data(ttl=3600)
def load_prices(filename):
    df = pd.read_csv(HERE / filename, parse_dates=["Date"])
    return df[df["Name"] != "FB"].sort_values(["Name", "Date"])


@st.cache_data(ttl=3600)
def load_info():
    """Logo, name and description for each ticker, from Info.xlsx."""
    sheet = openpyxl.load_workbook(HERE / "Info.xlsx", data_only=True).active
    rows = sheet.iter_rows(values_only=True)
    header = next(rows)
    info = {}
    for row in rows:
        item = dict(zip(header, row))
        ticker = str(item["INDEX"]).upper()
        ticker = "META" if ticker == "FB" else ticker
        info[ticker] = {
            "name": str(item["NAME"]).split(" (")[0],
            "logo": item["LOGO"],
            "about": ABOUT_FIXES.get(ticker, item["ABOUT"]),
        }
    return info


@st.cache_data(ttl=86400)
def load_commodities():
    out = {}
    for name, url in COMMODITIES.items():
        try:
            df = pd.read_csv(url)
            month = pd.to_datetime(df["Date"].astype(str).str[:7])
            out[name] = pd.Series(df["Price"].values, index=month)
        except Exception:
            pass  # the rest of the dashboard still works
    return pd.DataFrame(out)


def cut(df, period):
    """Rows of one stock inside the chosen period."""
    last = df["Date"].max()
    if period == "Max":
        return df
    if period == "YTD":
        return df[df["Date"].dt.year == last.year]
    return df[df["Date"] >= last - PERIODS[period]]


def candles(df, period):
    """Daily candles for short periods, weekly or monthly for long ones."""
    rule = {"5Y": "W-FRI", "Max": "MS"}.get(period)
    if rule is None:
        return df, "Daily"
    out = df.resample(rule, on="Date").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    return out.reset_index(), "Weekly" if period == "5Y" else "Monthly"


daily = load_prices("stock_data_combined_daily.csv")
info = load_info()
tickers = sorted(daily["Name"].unique())

tab_price, tab_risk, tab_corr = st.tabs(["Price", "Growth and risk", "Correlation"])

with tab_price:
    head, pick = st.columns([3, 2], vertical_alignment="center")
    with pick:
        ticker = st.selectbox("Company", tickers,
                              format_func=lambda t: info.get(t, {}).get("name", t))
    company = info.get(ticker, {"name": ticker, "logo": None, "about": None})
    with head:
        logo, title = st.columns([1, 6], vertical_alignment="center")
        if company["logo"]:
            logo.image(company["logo"], width=64)
        title.subheader(f"{company['name']} ({ticker})")

    left, right = st.columns([3, 2])
    with left:
        period = st.segmented_control("Time period", list(PERIODS), default="1Y") or "1Y"
    with right:
        chart = st.segmented_control(
            "Chart type", ["Mountain", "Candlestick"], default="Mountain",
            format_func=lambda c: icon(f"{c.lower()}-svgrepo-com.svg", c)) or "Mountain"

    stock = daily[daily["Name"] == ticker]
    view = cut(stock, period)
    first, last = view["Close"].iloc[0], view["Close"].iloc[-1]
    a, b, c = st.columns(3)
    a.metric("Last close", f"${last:,.2f}", f"{last / first - 1:+.1%} ({period})")
    b.metric("Period high", f"${view['High'].max():,.2f}")
    c.metric("Period low", f"${view['Low'].min():,.2f}")

    if chart == "Mountain":
        fig = go.Figure(go.Scatter(x=view["Date"], y=view["Close"], mode="lines",
                                   fill="tozeroy", line_color="#3d85c6",
                                   fillcolor="rgba(61,133,198,.25)", name="Close"))
        low, high = view["Close"].min(), view["Close"].max()
        pad = (high - low) * 0.08 or 1
        fig.update_yaxes(range=[max(low - pad, 0), high + pad])
        note = "Daily closing price."
    else:
        bars, step = candles(view, period)
        fig = go.Figure(go.Candlestick(x=bars["Date"], open=bars["Open"], high=bars["High"],
                                       low=bars["Low"], close=bars["Close"], name=ticker))
        fig.update_layout(xaxis_rangeslider_visible=False)
        if step == "Daily":
            fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
        note = f"{step} candles."
    fig.update_layout(height=430, margin=dict(l=0, r=0, t=10, b=0),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      yaxis_title="Price (USD)")
    st.plotly_chart(fig)
    st.caption(f"{note} Data up to {view['Date'].max():%d %B %Y}. Not investment advice.")

    if company["about"]:
        with st.expander(f"About {company['name']}"):
            st.write(company["about"])

# Monthly figures, leaving out the current month, which is not finished
monthly = load_prices("stock_data_combined_monthly.csv").pivot_table(
    index="Date", columns="Name", values="Close")
monthly = monthly[monthly.index < daily["Date"].max().to_period("M").to_timestamp()]


def window(years):
    prices = monthly.tail(12 * years + 1)
    return prices, prices.pct_change(fill_method=None).iloc[1:]


def years_picker(key):
    choice = st.segmented_control("Time period", ["1Y", "3Y", "5Y", "10Y"],
                                  default="5Y", key=key) or "5Y"
    return int(choice[:-1])


def growth(series):
    s = series.dropna()
    if len(s) < 13:
        return np.nan
    return (s.iloc[-1] / s.iloc[0]) ** (12 / (len(s) - 1)) - 1


with tab_risk:
    prices, returns = window(years_picker("risk"))
    stats = pd.DataFrame({
        "Yearly growth %": prices.apply(growth) * 100,
        "Volatility %": returns.std() * np.sqrt(12) * 100,
        "Largest fall %": (prices / prices.cummax() - 1).min() * 100,
    }).sort_values("Yearly growth %", ascending=False)
    st.dataframe(stats.round(0))
    fig = px.scatter(stats.dropna().reset_index(), x="Volatility %",
                     y="Yearly growth %", text="Name")
    fig.update_traces(textposition="top center", marker_size=12)
    st.plotly_chart(fig)

with tab_corr:
    prices, returns = window(years_picker("corr"))
    commodities = load_commodities()
    if commodities.empty:
        st.warning("Commodity prices could not be loaded.")
    else:
        returns = returns.join(commodities.pct_change(fill_method=None))
    fig = px.imshow(returns.corr(), text_auto=".2f", zmin=-1, zmax=1,
                    color_continuous_scale="RdBu_r", aspect="auto")
    fig.update_layout(height=600)
    st.plotly_chart(fig)
    st.caption("Monthly returns. 1 means they move together, 0 means no linear link.")
