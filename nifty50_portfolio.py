import os
import pandas as pd
import yfinance as yf

# Update this if your downloaded file has a different name
CSV_FILE_PATH = "ind_nifty50list.csv"


def load_nifty_csv(file_path):
    """Loads ticker symbols and names from the official NSE Nifty CSV."""
    if not os.path.exists(file_path):
        print(f"Error: Could not find '{file_path}' in the current folder.")
        print(
            "Please check the file name or rename your downloaded file to 'ind_nifty50list.csv'."
        )
        return None

    try:
        df = pd.read_csv(file_path)

        # Map standard NSE CSV column names
        # Standard NSE file contains 'Company Name' and 'Symbol'
        if "Symbol" not in df.columns:
            print("Error: Could not find 'Symbol' column in the CSV.")
            return None

        name_col = (
            "Company Name" if "Company Name" in df.columns else "Symbol"
        )

        df_clean = pd.DataFrame(
            {
                # Append .NS suffix for Yahoo Finance lookup
                "Ticker": df["Symbol"].astype(str).str.strip() + ".NS",
                "Name": df[name_col].astype(str).str.strip(),
            }
        )

        return df_clean

    except Exception as e:
        print(f"Error reading CSV file: {e}")
        return None


def fetch_and_rank_stocks(df_stocks, top_n=6):
    """Fetches real-time price & market cap for Nifty 50 stocks, then ranks top N by Market Cap."""
    print(
        f"\nFetching live market data for all {len(df_stocks)} Nifty stocks from Yahoo Finance..."
    )
    print("This may take a few seconds...\n")

    results = []

    for _, row in df_stocks.iterrows():
        ticker_symbol = row["Ticker"]
        company_name = row["Name"]

        try:
            ticker = yf.Ticker(ticker_symbol)
            hist = ticker.history(period="1d")

            if hist.empty:
                continue

            latest_price = hist["Close"].iloc[-1]
            market_cap = ticker.info.get("marketCap", 0)

            results.append(
                {
                    "Ticker": ticker_symbol,
                    "Name": company_name,
                    "Price": round(latest_price, 2),
                    "MarketCap": market_cap,
                }
            )
        except Exception:
            continue

    if not results:
        return None

    # Rank companies by Market Cap in descending order and select top N
    df_results = pd.DataFrame(results)
    df_sorted = df_results.sort_values(
        by="MarketCap", ascending=False
    ).head(top_n)
    df_sorted.reset_index(drop=True, inplace=True)
    df_sorted.index += 1  # 1-based index for selection numbers
    return df_sorted


def main():
    print("==================================================")
    print("    NIFTY 50 REAL-TIME PORTFOLIO ALLOCATOR       ")
    print("==================================================")

    # 1. Load Downloaded NSE CSV File
    companies_df = load_nifty_csv(CSV_FILE_PATH)
    if companies_df is None:
        return

    # 2. Ask User for Investment Budget
    while True:
        try:
            raw_budget = input("\nEnter your total investment budget (INR): ")
            cleaned_budget = (
                raw_budget.replace(",", "").replace("₹", "").replace("$", "")
            )
            budget = float(cleaned_budget)
            if budget > 0:
                break
            print("Budget must be greater than zero.")
        except ValueError:
            print("Please enter a valid numeric value.")

    # 3. Fetch Real-time Market Data and Rank Top 6 by Market Cap
    top_stocks = fetch_and_rank_stocks(companies_df, top_n=6)
    if top_stocks is None or top_stocks.empty:
        print("Failed to fetch live stock data. Please try again.")
        return

    print("--- TOP 6 NIFTY 50 COMPANIES BY MARKET CAP ---")
    display_df = top_stocks.copy()
    display_df["MarketCap (Billion)"] = (
        display_df["MarketCap"] / 1e9
    ).round(2)
    display_df["Share Price Today (INR)"] = display_df["Price"]

    print(
        display_df[
            ["Name", "Ticker", "Share Price Today (INR)", "MarketCap (Billion)"]
        ]
    )

    # 4. User Selects Preferred Companies
    print(
        f"\nSelect companies you want to invest in (enter numbers 1 to {len(top_stocks)} separated by commas):"
    )

    selected_indices = []
    while True:
        try:
            user_choices = input("\nYour choices (e.g., 1, 2, 4): ").strip()
            choices = [int(c.strip()) for c in user_choices.split(",")]

            valid_choices = [c for c in choices if 1 <= c <= len(top_stocks)]
            if valid_choices:
                selected_indices = list(set(valid_choices))  # Remove duplicates
                break
            print(f"Please enter valid numbers between 1 and {len(top_stocks)}.")
        except ValueError:
            print("Invalid input format. Enter numbers separated by commas.")

    # 5. Equal Weight Calculation
    selected_stocks = top_stocks.loc[selected_indices]
    num_selected = len(selected_stocks)
    alloc_per_company = budget / num_selected

    portfolio = []
    for _, row in selected_stocks.iterrows():
        price = row["Price"]
        shares = int(alloc_per_company // price)
        spent = round(shares * price, 2)

        portfolio.append(
            {
                "Company Name": row["Name"],
                "Ticker": row["Ticker"].replace(".NS", ""),
                "Share Price Today": f"₹{price:,.2f}",
                "Target Budget": f"₹{alloc_per_company:,.2f}",
                "Shares to Buy": shares,
                "Actual Spend": spent,
            }
        )

    results_df = pd.DataFrame(portfolio)
    total_spent = results_df["Actual Spend"].sum()
    remaining_cash = budget - total_spent

    # Print Formatted Results
    print("\n" + "=" * 75)
    print("                    FINAL PORTFOLIO ALLOCATION SUMMARY            ")
    print("=" * 75)
    print(results_df.to_string(index=False))
    print("-" * 75)
    print(f"Total Budget      : ₹{budget:,.2f}")
    print(f"Total Invested    : ₹{total_spent:,.2f}")
    print(f"Remaining Unused Cash : ₹{remaining_cash:,.2f}")
    print("=" * 75)


if __name__ == "__main__":
    main()