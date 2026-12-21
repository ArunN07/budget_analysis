---
name: financial-ml-modeling
description: "Implement fast (<150ms) pure-Python personal finance ML models: Holt-Winters triple exponential smoothing, MAD outlier winsorization, 500-path Monte Carlo simulation, K-Means++ clustering, and CFP advisory ratios."
---

# Financial ML & Advisory Modeling Skill

## Algorithms Implemented (Pure Python Stdlib)
- **Outlier-Robust Holt-Winters (`app/ml_engine.py`):** Median + `3.2 * 1.4826 * MAD` winsorization caps one-off capital spikes (e.g., ₹20L property payment) before grid-searching `(alpha, beta, gamma, phi)` on 6-month walk-forward backtest RMSE/MAPE.
- **Bootstrap Monte Carlo (500 paths):** Samples empirical 24-month residuals to generate P10 (pessimistic), P50 (median), and P90 (optimistic) expense and Net Worth fan bands + Probability of Positive Savings.
- **Deterministic K-Means++ (`_kmeans_pp`):** Standardized feature clustering for Monthly Spending Regimes (K=4), Category Behavior Matrix (K=4), and Borrower Risk Tiers (K=3).
- **CFP & Deep Advisory (`app/deep_insights.py`):** Emergency Fund Runway, Fixed Commitment Ratio, FI 25x Progress, 5-Year 12% CAGR SIP projection, Loan Utilization, Category Pros & Cons (A/B/C grades), EQ/Values Radar, and Time-Series Rolling 12M / Payday Depletion / 3M-vs-12M Momentum Crossover.

## Domain Invariants
- Always exclude `Transfer` and `Loan To`/`Loan From` from operating spend unless explicitly requested.
- Classify `LIC Premium` / `Parents LIC Premium` as **Savings / Wealth**.
- Exclude net lenders (`returned > lent * 1.15` and gap `> 10000`) from Borrower Loyalty and cap return rate at `100.0%`.
