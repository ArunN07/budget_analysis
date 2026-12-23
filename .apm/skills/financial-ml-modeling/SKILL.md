---
name: financial-ml-modeling
description: "Pure-Python personal finance models: competing forecasts with rolling back-tests, error-path Monte Carlo, bill detection, change points, isolation forest, survival analysis, silhouette-chosen clusters, and CFP advisory ratios."
---

# Financial ML & Advisory Modeling Skill

## Models (Pure Python Stdlib)
| Question | Model | Where |
|---|---|---|
| What will income and spending be? | Eight models compete on rolling 1–6 month forecasts. The best three on older months are blended, then scored on newer months. A direct total competes with a sum of five components | `forecasting.py` |
| How sure is it? | Whole back-test error paths are resampled, which keeps the link between months and between income and spending | `simulate()` |
| Where will this month end? | Typical day-by-day curve plus known bills | `build_month_landing` |
| What is due next? | Rhythm detection per payee and description | `build_bill_calendar` |
| Which payments are odd? | Isolation forest with a plain reason | `build_unusual_payments` |
| When did my cost of living change? | Penalised change-point segmentation | `build_spending_eras` |
| Will lent money come back? | FIFO matching and Kaplan-Meier curves, calibrated on what really happened last year | `build_lending_outlook` |
| Is next month risky? | Logistic model, tested walk-forward. It currently has no skill, so it reports history instead | `build_month_risk` |
| Which months, categories, or payees are alike? | K-means++ with `k` chosen by silhouette | `clustering.py`, `ml_engine.py` |
| What changed after a date in my life? | Two periods compared per area with a rank test, an inflation allowance, and a check for single large payments | `separation.py` |
| How well did I invest? | Money-weighted returns against a deposit, habit scores, patterns with evidence | `investing.py` |
| What does my money stand for? | Value shares, yearly clusters as life chapters, and five scored money skills | `purpose.py` |

CFP ratios, loan utilisation, category grades, and time-series signals stay in `deep_insights.py`. Advice text lives in `advisor.py`.

## Rules
- Train only on `engine.complete_months()`; an in-progress month looks like a collapse in income.
- Income is `t.earned` and spending is `t.spend`. Loan disbursals, investment withdrawals, and an in-progress month in the income series wreck the fit.
- Choose a model on older months and score it on newer ones. Scoring on the months used for the choice looks better than it is.
- Report accuracy as "usual miss" and "better than a simple guess". Report how often the 80% range held, even when that is well below 80%.
- Start net worth paths from `engine.projection_base_net_worth(account)`.
- Losses and fees are net of refunds. A failed card payment is often refunded to a different account.
- Wrap INR thresholds in `profile.scaled()`. Cache with `engine.memo()`.

## Domain Invariants
- Always exclude `Transfer` and `Loan To`/`Loan From` from operating spend unless explicitly requested.
- Wealth means the Savings pillar everywhere (`Ornaments` are Luxury). FI progress uses contributions minus withdrawals.
- Classify `LIC Premium` / `Parents LIC Premium` as **Savings / Wealth**.
- Exclude net lenders (`returned > lent * 1.15` and gap `> 10000`) from Borrower Loyalty and cap return rate at `100.0%`.
