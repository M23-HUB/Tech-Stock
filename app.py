"""Tech stock dashboard. Run with: streamlit run app.py"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

HERE = Path(__file__).parent
EXCLUDE = ["FB"]  # "FB" is no longer Meta's ticker
COMMODITIES = {
    "Gold": ("https://raw.githubusercontent.com/datasets/gold-prices/main/data/monthly.csv", "Price"),
    "Brent oil": ("https://raw.githubusercontent.com/datasets/oil-prices/main/data/brent-monthly.csv", "Price"),
}

st.set_page_config(page_title="Tech Stock Dashboard", layout="wide")


@st.cache_data(ttl=3600)
def load_prices(filename):
    df = pd.read_csv(HERE / filename, parse_dates=["Date"])
    df = df[~df["Name"].isin(EXCLUDE)]
    return df.pivot_table(index="Date", columns="Name", values="Close").sort_index()


@st.cache_data(ttl=86400)
def load_commodities():
    out = {}
    for name, (url, column) in COMMODITIES.items():
        try:
            df = pd.read_csv(url)
            month = pd.to_datetime(df["Date"].astype(str).str[:7])
            out[name] = pd.Series(df[column].values, index=month)
        except Exception:
            pass  # the rest of the dashboard still works
    return pd.DataFrame(out)


@st.cache_data(ttl=3600)
def load_news():
    path = HERE / "company_info.json"
    return json.loads(path.read_text()) if path.exists() else {}


daily = load_prices("stock_data_combined_daily.csv")
monthly = load_prices("stock_data_combined_monthly.csv")
# Leave out the current month, which is not finished
monthly = monthly[monthly.index < daily.index.max().to_period("M").to_timestamp()]

st.title("Tech Stock Dashboard")
st.caption(f"Daily prices up to {daily.index.max():%d %B %Y}. Not investment advice.")

tickers = st.sidebar.multiselect("Stocks", list(daily.columns), default=list(daily.columns))
years = st.sidebar.slider("Years of history", 1, 10, 5)
if not tickers:
    st.info("Pick at least one stock in the sidebar.")
    st.stop()

# Monthly figures: n years of returns need 12n + 1 prices
prices = monthly[tickers].tail(12 * years + 1)
returns = prices.pct_change(fill_method=None).iloc[1:]


def growth(series):
    s = series.dropna()
    if len(s) < 13:
        return np.nan
    return (s.iloc[-1] / s.iloc[0]) ** (12 / (len(s) - 1)) - 1


stats = pd.DataFrame({
    "Yearly growth %": prices.apply(growth) * 100,
    "Volatility %": returns.std() * np.sqrt(12) * 100,
    "Largest fall %": (prices / prices.cummax() - 1).min() * 100,
}).sort_values("Yearly growth %", ascending=False)

best, calmest = stats["Yearly growth %"].idxmax(), stats["Volatility %"].idxmin()
left, right = st.columns(2)
left.metric("Fastest growth per year", best, f"{stats.loc[best, 'Yearly growth %']:.0f}%")
right.metric("Lowest volatility", calmest, f"{stats.loc[calmest, 'Volatility %']:.0f}%", delta_color="off")

tab_price, tab_risk, tab_corr, tab_news = st.tabs(["Prices", "Growth and risk", "Correlation", "News"])

with tab_price:
    window = daily.loc[daily.index >= daily.index.max() - pd.DateOffset(years=years), tickers]
    rebased = window / window.bfill().iloc[0] * 100
    fig = px.line(rebased, labels={"value": "Start = 100", "Name": "Stock"}, log_y=True)
    st.plotly_chart(fig)
    st.caption("Each stock starts at 100, so lines compare growth. The scale is logarithmic.")

with tab_risk:
    st.dataframe(stats.round(0))
    plot = stats.dropna().reset_index()
    fig = px.scatter(plot, x="Volatility %", y="Yearly growth %", text="Name")
    fig.update_traces(textposition="top center", marker_size=12)
    st.plotly_chart(fig)

with tab_corr:
    commodities = load_commodities()
    table = returns.copy()
    if commodities.empty:
        st.warning("Commodity prices could not be loaded.")
    else:
        table = table.join(commodities.pct_change(fill_method=None))
    fig = px.imshow(table.corr(), text_auto=".2f", zmin=-1, zmax=1,
                    color_continuous_scale="RdBu_r", aspect="auto")
    fig.update_layout(height=600)
    st.plotly_chart(fig)
    st.caption("Monthly returns. 1 means they move together, 0 means no linear link.")

with tab_news:
    news = load_news()
    found = False
    for ticker in tickers:
        items = news.get(ticker, {}).get("top_news")
        if isinstance(items, list):
            found = True
            st.subheader(ticker)
            for item in items:
                if item.get("link"):
                    st.markdown(f"- [{item['title']}]({item['link']}) ({item.get('source')})")
    if not found:
        st.info("No recent news for the selected stocks.")
