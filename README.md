# Equal Weight Portfolio Allocator — NIFTY 50

Simple Streamlit app to build an equal-weight stock allocation for NIFTY 50 stocks.

Quick start

1. Create and activate a Python environment (recommended):

```bash
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

2. Run the app:

```bash
streamlit run app.py
```

Push to GitHub

Option A — using Git and GitHub web UI (manual remote):

```bash
git init
git add .
git commit -m "Initial commit: Streamlit NIFTY50 allocator"
# create a repo on GitHub (name it e.g. Fintech) and then add the remote
git remote add origin https://github.com/harika0812/Fintech.git
git branch -M main
git push -u origin main
```

Option B — using GitHub CLI (recommended if installed):

```bash
gh auth login
gh repo create harika0812/Fintech --public --source=. --remote=origin --push
```

Notes
- If you want me to create the remote repository for you, I cannot push on your behalf here — run the `gh` commands locally or provide the remote URL and I will prepare the exact commands.
- The app expects `ind_nifty50list.csv` in the project root; you can upload it via the sidebar if missing.
