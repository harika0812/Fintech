import os
import io
import math
import time
from typing import List, Tuple

import logging
import pandas as pd
import streamlit as st
import yfinance as yf
from concurrent.futures import ThreadPoolExecutor, as_completed


CSV_FILENAME = "ind_nifty50list.csv"

# Reduce Streamlit logging noise when running outside the Streamlit runner
logging.getLogger("streamlit").setLevel(logging.ERROR)


def safe_rerun():
    """Try to rerun the Streamlit script. If the runtime doesn't have experimental_rerun,
    fall back to changing a query param which triggers a rerun in most Streamlit versions.
    """
    try:
        st.experimental_rerun()
    except Exception:
        try:
            params = st.experimental_get_query_params() or {}
            params["_refresh"] = [str(time.time())]
            st.experimental_set_query_params(**params)
        except Exception:
            # Last resort: set a session_state flag to force UI change; nothing more we can do
            st.session_state["__refresh_fallback"] = time.time()


def load_company_list(csv_path: str) -> pd.DataFrame:
    """Load companies from a CSV file. Expect columns 'Symbol' and 'Company Name'."""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"CSV not found at: {csv_path}")

    df = pd.read_csv(csv_path)
    # Normalize column names
    expected = [c for c in df.columns if c.lower() in ("symbol", "company name")]
    # Try common alternatives
    if "Symbol" not in df.columns and "symbol" in df.columns:
        df = df.rename(columns={"symbol": "Symbol"})
    if "Company Name" not in df.columns and "company name" in df.columns:
        df = df.rename(columns={"company name": "Company Name"})

    if "Symbol" not in df.columns or "Company Name" not in df.columns:
        raise ValueError("CSV must contain 'Symbol' and 'Company Name' columns")

    # Ensure ticker format for Yahoo Finance (append .NS if not present)
    df = df.copy()
    df["Ticker"] = df["Symbol"].astype(str).str.upper().apply(lambda s: s if s.endswith(".NS") else s + ".NS")
    return df[["Company Name", "Symbol", "Ticker"]]


@st.cache_data(ttl=60 * 60)
def fetch_market_data(tickers: Tuple[str, ...], refresh_ts: float = 0.0) -> pd.DataFrame:
    """Fetch latest close price and market cap for a list/tuple of tickers using yfinance.

    Uses a thread pool to fetch multiple tickers in parallel to avoid blocking on slow requests.
    Returns a DataFrame with index Ticker and columns: price, market_cap
    """

    def fetch_one(ticker: str) -> dict:
        try:
            t = yf.Ticker(ticker)
            # Try fast_info first (faster)
            fi = getattr(t, "fast_info", {}) or {}
            price = fi.get("last_price")
            market_cap = fi.get("market_cap")

            # If price missing, try history (safe fallback)
            if price is None:
                try:
                    hist = t.history(period="7d")
                    if not hist.empty:
                        price = float(hist["Close"].iloc[-1])
                except Exception:
                    price = float("nan")

            # If market cap still missing, try the info dict (may be slower or limited)
            if market_cap is None:
                try:
                    info = getattr(t, "info", {}) or {}
                    market_cap = info.get("marketCap") or info.get("market_cap") or info.get("enterpriseValue")
                except Exception:
                    market_cap = None

            return {"Ticker": ticker, "price": float(price) if price is not None else float("nan"), "market_cap": market_cap}
        except Exception:
            return {"Ticker": ticker, "price": float("nan"), "market_cap": None}

    results = []
    # Use a modest thread pool to parallelize network calls
    max_workers = min(12, max(2, len(tickers)))
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futures = {ex.submit(fetch_one, t): t for t in tickers}
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception:
                results.append({"Ticker": futures[fut], "price": float("nan"), "market_cap": None})

    df = pd.DataFrame(results).set_index("Ticker")
    return df


def human_billions(x):
    try:
        return float(x) / 1e9
    except Exception:
        return None


def build_allocation_table(selected_df: pd.DataFrame, budget: float) -> pd.DataFrame:
    n = len(selected_df)
    if n == 0:
        return pd.DataFrame()

    equal_alloc = float(budget) / n
    rows = []
    total_spent = 0.0
    for idx, r in selected_df.iterrows():
        price = r.get("price", float("nan"))
        if not price or math.isnan(price) or price <= 0:
            shares = 0
            spent = 0.0
        else:
            shares = int(equal_alloc // price)
            spent = shares * price
        total_spent += spent
        rows.append(
            {
                "Company Name": r.get("Company Name"),
                "Ticker": idx,
                "Price": price,
                "Allocation (INR)": equal_alloc,
                "Shares": shares,
                "Spent (INR)": spent,
            }
        )

    out = pd.DataFrame(rows)
    return out


def main():
    st.set_page_config(page_title="Equal Weight Portfolio Allocator", layout="wide")
    st.title("Equal Weight Portfolio Allocator — NIFTY 50")

    # Sidebar inputs (user-centric labels and help)
    st.sidebar.header("Portfolio Settings")
    default_budget = 100000
    budget = st.sidebar.number_input(
        "Total Investment (INR)", min_value=1, value=default_budget, step=100,
        help="Enter the total amount you want to invest. Example: 100000 for ₹100,000"
    )

    # Theme choice (simple) - keep default light for most users
    theme = st.sidebar.selectbox("App Theme", ["Light", "Dark"], index=0, help="Choose a light or dark display theme")
    if theme == "Dark":
        st.markdown(
            """
            <style>
            .reportview-container, header, footer {background-color:#0e1117 !important; color: #e6eef6}
            .stButton>button {background-color:#0b74de; color: white}
            .stMetricValue {color: #e6eef6}
            </style>
            """,
            unsafe_allow_html=True,
        )

    # Refresh controls (user-friendly)
    st.sidebar.markdown("---")
    if "refresh_ts" not in st.session_state:
        st.session_state["refresh_ts"] = 0.0

    if st.sidebar.button("Refresh prices now", help="Fetch the latest market prices from Yahoo Finance"):
        st.session_state["refresh_ts"] = time.time()
        safe_rerun()

    refresh_on_load = st.sidebar.checkbox("Auto-refresh prices on load", value=False, help="Automatically fetch latest prices each time you open the app")
    if refresh_on_load:
        st.session_state["refresh_ts"] = time.time()

    # Load company list from CSV or allow upload
    csv_path = os.path.join(os.getcwd(), CSV_FILENAME)
    companies_df = None
    uploaded_file = None
    try:
        companies_df = load_company_list(csv_path)
    except Exception:
        uploaded_file = st.sidebar.file_uploader("Upload ind_nifty50list.csv (CSV with Symbol and Company Name)", type=["csv"])
        if uploaded_file is not None:
            try:
                companies_df = pd.read_csv(uploaded_file)
                if "Symbol" not in companies_df.columns and "symbol" in companies_df.columns:
                    companies_df = companies_df.rename(columns={"symbol": "Symbol"})
                if "Company Name" not in companies_df.columns and "company name" in companies_df.columns:
                    companies_df = companies_df.rename(columns={"company name": "Company Name"})
                if "Symbol" not in companies_df.columns or "Company Name" not in companies_df.columns:
                    st.error("Uploaded CSV must contain 'Symbol' and 'Company Name' columns")
                    st.stop()
                companies_df["Ticker"] = companies_df["Symbol"].astype(str).str.upper().apply(lambda s: s if s.endswith(".NS") else s + ".NS")
                companies_df = companies_df[["Company Name", "Symbol", "Ticker"]]
            except Exception as e:
                st.error(f"Failed to read uploaded CSV: {e}")
                st.stop()
        else:
            st.warning(f"CSV '{CSV_FILENAME}' not found. Please upload the file in the sidebar.")
            st.stop()

    # Choose top N companies by market cap to display
    max_top = min(10, len(companies_df))
    top_n = st.sidebar.slider(
        "Show top companies (by market cap)", min_value=1, max_value=max_top, value=6,
        help="Select how many of the largest companies to view and choose from",
    )

    # Fetch market data for all tickers in the companies_df (cache this heavy operation)
    tickers = tuple(companies_df["Ticker"].tolist())
    refresh_ts = float(st.session_state.get("refresh_ts", 0.0))

    # Show a friendly robot animation while fetching market data
    def _show_robot_loading(container):
        robot_html = """
        <div style="display:flex;align-items:center;gap:16px;">
          <div style="font-size:48px;line-height:1">🤖</div>
          <div>
            <div style="font-weight:700;font-size:18px;margin-bottom:4px">Fetching live prices</div>
            <div style="color:#6c757d;font-size:14px">Hold tight — our robo is fetching the latest market data<span class="r-dot">.</span><span class="r-dot">.</span><span class="r-dot">.</span></div>
          </div>
        </div>
        <style>
        .r-dot {opacity:0; animation: rblink 1s infinite}
        .r-dot:nth-child(1){animation-delay:0.0s}
        .r-dot:nth-child(2){animation-delay:0.2s}
        .r-dot:nth-child(3){animation-delay:0.4s}
        @keyframes rblink { 0% {opacity:0} 50% {opacity:1} 100% {opacity:0} }
        </style>
        """
        container.markdown(robot_html, unsafe_allow_html=True)

    placeholder = st.empty()
    try:
        _show_robot_loading(placeholder)
        market_df = fetch_market_data(tickers, refresh_ts)
    finally:
        # clear the loading UI once done (or on error)
        placeholder.empty()

    # Merge
    merged = companies_df.set_index("Ticker").join(market_df)
    # Sort by market cap (None becomes small)
    merged["market_cap_filled"] = merged["market_cap"].fillna(-1)
    merged_sorted = merged.sort_values("market_cap_filled", ascending=False)

    # Prepare display columns
    display_df = merged_sorted.copy()
    display_df["Market Cap (B)"] = display_df["market_cap"].apply(lambda x: round(human_billions(x), 2) if x else None)
    display_df["Price (INR)"] = display_df["price"].apply(lambda x: round(x, 2) if pd.notna(x) else None)
    display_df_display = display_df[["Company Name", "Price (INR)", "Market Cap (B)"]].head(top_n)

    # Determine the minimum stock price among the top-N candidates (raw prices)
    top_candidates = display_df.head(top_n)
    min_price = None
    try:
        if not top_candidates["price"].dropna().empty:
            min_price = float(top_candidates["price"].dropna().min())
    except Exception:
        min_price = None

    # If the user's total budget cannot buy even one share of the cheapest top-N stock, prompt immediately
    if min_price is not None and float(budget) < min_price:
        st.error(
            f"Your total investment (₹{budget:,.0f}) cannot buy a single share of any of the top {top_n} companies. "
            f"Cheapest among these is ₹{min_price:,.2f}."
        )

        # Fallback: search the full company list for any affordable stocks
        affordable_all = []
        try:
            # display_df holds the prices for all companies we merged
            affordable_mask = display_df["price"].notna() & (display_df["price"] <= float(budget))
            affordable_all = display_df[affordable_mask]
        except Exception:
            affordable_all = []

        col_a, col_b = st.columns(2)
        if not affordable_all.empty:
            count_aff = len(affordable_all)
            cheapest_idx = affordable_all["price"].idxmin()
            cheapest_name = affordable_all.loc[cheapest_idx, "Company Name"]
            cheapest_price = affordable_all.loc[cheapest_idx, "price"]
            st.info(f"{count_aff} stock(s) in the full list are affordable with your budget. Cheapest is {cheapest_name} at ₹{cheapest_price:,.2f}.")
            if col_a.button("Auto-pick cheapest affordable (from all companies)"):
                st.session_state["auto_select"] = [cheapest_name]
                safe_rerun()
            if col_b.button("Show affordable list"):
                st.table(affordable_all[["Company Name", "price", "market_cap"]].rename(columns={"price": "Price (INR)", "market_cap": "Market Cap"}))
        else:
            if col_a.button("Auto-pick cheapest top-N stock"):
                try:
                    cheapest_idx = top_candidates["price"].idxmin()
                    cheapest_name = top_candidates.loc[cheapest_idx, "Company Name"]
                    st.session_state["auto_select"] = [cheapest_name]
                    safe_rerun()
                except Exception:
                    st.warning("Unable to auto-pick the cheapest stock. You can increase your budget or upload a custom list.")
            if col_b.button("I will increase my budget"):
                st.info("Increase your Total Investment amount in the sidebar and then click Refresh prices now.")

        st.stop()

    st.subheader("Top Companies — Quick View")
    st.markdown("Choose companies from the list below. Tickers are hidden by default for clarity.")
    # show friendly table
    table_display = display_df_display.reset_index()[["Company Name", "Price (INR)", "Market Cap (B)"]].reset_index(drop=True)
    table_display.index = table_display.index + 1
    st.table(table_display)

    st.subheader("Select Companies")
    st.markdown("Pick one or more companies to allocate your investment. Use the 'Advanced' view to see tickers.")
    show_advanced = st.checkbox("Show tickers and advanced details", value=False)
    reset_default_count = min(3, len(table_display))
    options = table_display["Company Name"].tolist()
    option_to_ticker = {row["Company Name"]: display_df_display.reset_index().set_index("Company Name").loc[row["Company Name"], "Ticker"] for _, row in table_display.reset_index().iterrows()}
    # default select top 3 company names for convenience (or use auto-select from session)
    default_sel = options[:reset_default_count]
    auto_sel = st.session_state.get("auto_select", None)
    # Ensure default values exist in the current options to avoid Streamlit errors
    def _sanitize_defaults(defaults, options_list):
        if not defaults:
            return []
        return [d for d in defaults if d in options_list]

    if auto_sel is not None:
        multiselect_default = _sanitize_defaults(auto_sel, options)
        # if nothing remains, fall back to the standard default
        if not multiselect_default:
            multiselect_default = _sanitize_defaults(default_sel, options)
            # clear stale auto_select to avoid repeated invalid defaults
            st.session_state.pop("auto_select", None)
    else:
        multiselect_default = _sanitize_defaults(default_sel, options)

    selected = st.multiselect("Which companies do you want to invest in?", options, default=multiselect_default)

    if show_advanced:
        adv = display_df_display.reset_index()[["Ticker", "Company Name", "Price (INR)", "Market Cap (B)"]]
        st.expander("Advanced: show tickers and raw data", expanded=False).write(adv)

    st.subheader("Allocation & Purchase Plan")
    if not selected:
        st.info("No companies selected — pick some from the list above to build your allocation.")
        st.stop()

    # Build selected dataframe for calculations (map company name -> ticker)
    selected_tickers = [option_to_ticker[s] for s in selected]
    selected_df = display_df.loc[selected_tickers]

    alloc_table = build_allocation_table(selected_df, budget)

    total_spent = alloc_table["Spent (INR)"].sum() if not alloc_table.empty else 0.0
    remaining = float(budget) - float(total_spent)

    # Present friendly metrics
    col1, col2, col3 = st.columns(3)
    col1.metric("Total Budget", f"₹{budget:,.0f}")
    col2.metric("Estimated Spent", f"₹{total_spent:,.0f}")
    col3.metric("Estimated Remaining", f"₹{remaining:,.0f}")

    # If no whole shares can be purchased for any selected company, show helpful guidance
    if alloc_table["Shares"].sum() == 0:
        per_allocation = float(budget) / max(1, len(selected))
        # find the minimum price among selected companies to inform user
        min_price = selected_df["price"].dropna().min() if not selected_df["price"].dropna().empty else None
        if min_price is None or per_allocation < (min_price or float("inf")):
            st.warning(
                "With the current budget and number of selections, you cannot purchase a whole share of any selected stock. "
                "Increase your budget or select fewer, or let the app auto-pick affordable stocks for you."
            )
            if st.button("Auto-pick affordable stocks"):
                # pick companies from the displayed top list that are affordable per allocation
                affordable = []
                per_alloc = per_allocation
                # display_df contains prices in 'price'
                for tkr, row in display_df_display.reset_index().set_index("Company Name").iterrows():
                    # get underlying price from display_df (not rounded)
                    try:
                        price_val = display_df.loc[display_df["Company Name"] == tkr, "price"].iloc[0]
                    except Exception:
                        price_val = None
                    if price_val and price_val <= per_alloc:
                        affordable.append(tkr)
                # fallback: if nothing affordable, try selecting the single cheapest
                if not affordable:
                    # find cheapest overall in the displayed set
                    try:
                        cheapest = display_df["price"].dropna().idxmin()
                        cheapest_name = display_df.loc[cheapest, "Company Name"]
                        affordable = [cheapest_name]
                    except Exception:
                        affordable = default_sel
                st.session_state["auto_select"] = affordable
                safe_rerun()

    st.markdown("### Allocation Summary")
    st.markdown("Below is the suggested equal-weight allocation with whole-share purchases. Adjust selections if needed.")
    st.table(alloc_table.style.format({"Price": "{:.2f}", "Allocation (INR)": "{:.2f}", "Spent (INR)": "{:.2f}"}))

    # CSV download (friendly label)
    csv_buf = io.StringIO()
    alloc_table.to_csv(csv_buf, index=False)
    csv_bytes = csv_buf.getvalue().encode("utf-8")

    st.download_button("Download allocation (CSV)", data=csv_bytes, file_name="allocation.csv", mime="text/csv", help="Download the table shown above as a CSV file")


if __name__ == "__main__":
    main()
