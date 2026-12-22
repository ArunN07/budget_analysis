# Financial Domain Rules & Edge Cases

These domain rules were established directly from Arun's 13+ year BudgetPulse dataset (2013–2026, ~29,800 transactions across 20 accounts) and **must be preserved** in future updates.

## 1. Account Balances & Credit Card Sign Convention
- BudgetPulse displays Credit Card opening and current balances as **positive debt owed** (e.g., `₨30,649.00`).
- In `data/account_initial_balances.csv`, `Signed Initial Balance` and `Signed Current Balance` negate Credit Card values (`-30649.00`) so Net Worth = `Assets + Liabilities` accurately.
- **Live Balance Source of Truth:** `BudgetEngine.get_account_balances()` uses BudgetPulse's live `signed_current_balance` (`budgetpulse_balance`) for the Net Worth KPI, Credit Health, and Net Worth Waterfall chart so **ICICI Bank** matches BudgetPulse's exact `₹2,000.00` (BudgetPulse's CSV export for ICICI Bank has an upstream `₹16,700.00` reconciliation difference, which remains transparently visible in the Account Reconciliation table).

## 2. Transaction Classification & 4-Pillar Flow

```mermaid
flowchart TD
    TX[Raw Transaction] --> Q1{Category == Transfer?}
    Q1 -->|Yes| TR[kind: transfer<br/>Excluded by default]
    Q1 -->|No| Q2{Category in<br/>Loan To / Loan From?}
    Q2 -->|Yes| LN[kind: loan<br/>Strict Loan Ledger · No Gifts]
    Q2 -->|No| Q3{Amount >= 0?}
    Q3 -->|Yes| INC[kind: income<br/>Income Drilldown & Cashflow]
    Q3 -->|No| EXP[kind: expense<br/>4-Pillar Segregation]

    EXP --> B1[Savings & Investments<br/>Investments · Chits · LIC Premium · Father's Business]
    EXP --> B2[Luxury<br/>Trip · Shopping · Gadgets · Ornaments]
    EXP --> B3[Wants<br/>Outside Food · Gift · Personal · Dharma · Fees]
    EXP --> B4[Needs<br/>Household · Family · Medical · EMI/Loan · Insurance]
```

| Kind | Categories | Default in Operating Budget |
|---|---|---|
| `transfer` | `Transfer` | Excluded (`exclude_transfers=true`) |
| `loan` | `Loan To`, `Loan From` | Excluded (`exclude_loans=true`) |
| `income` | Non-transfer/loan with `amount >= 0` | Included |
| `expense` | Non-transfer/loan with `amount < 0` | Included |

- **Strict Loan Isolation:** `Gift` is **never** included in Loans. Clicking any borrower in Debt Loyalty passes `kind=loan` to `/api/transactions` so only `Loan To` and `Loan From` appear.

## 3. 4-Level Drilldown Hierarchy

```mermaid
flowchart LR
    R[Root: Expenses / Income] --> L1[Level 1: Category]
    L1 --> L2[Level 2: Description]
    L2 --> L3[Level 3: Payee]
    L3 --> L4[Level 4: Note]
    L4 --> DR[Slide-Over Transaction Drawer<br/>GET /api/transactions]
```
- Every drilldown chart (Donut, Pie, Bar, Treemap, Sunburst, Circle Pack, Icicle, Overview charts, Sankey) follows:
  **`Category → Description → Payee → Note → Transactions`**
- Blank notes display as `(No Note)`.
- Tail slices (`Other (N)`) are virtual drillable nodes (`makeOtherGroupNode`) — never dead-end buckets.

## 4. 4-Pillar Segregation (`Needs · Wants · Luxury · Savings`)
- **Savings & Investments:** `Investments`, `Chits`, `LIC Premium`, `Parents LIC Premium`, `Father's Business`, `Savings`, `Mutual Funds`, `Stocks`, `FD/PPF/NPS`.
- **Luxury:** `Trip`, `Family Trip`, `Shopping`, `Gadgets`, `Ornaments`, `Entertainment`, `Movies`, `Party`, `Dining`, `Hotel`.
- **Wants:** `Outside Food and Snacks`, `Gift`, `Personal Expense`, `Dharma`, `Homa's and Pooja's`, `Temple`, `Pilgrimage`, `Internet Payment Loses`, `Transaction Fee`.
- **Needs:** All remaining essential living, family, medical, insurance, utility, transportation, and EMI/Loan obligations.

## 5. Borrower Debt Return Loyalty
- Always computed on the **All-Time Ledger** (respecting Account filter) so multi-month loans remain accurate even when viewing a single month.
- **Net Lenders Excluded:** Counterparties where `returned > lent * 1.15` and `returned - lent > ₹10,000` (e.g., `Mother`, where you received ₹5.87L vs ₹1.94L paid back) are lenders to you, not borrowers, and are excluded from the Borrowers table.
- **Return Rate Cap:** Borrower return rate is capped at `100.0%`.

## 6. Panel Scope Highlighting
- **Sky-Blue (`Filtered: <Year · Month · Account>`):** Panels dynamically filtered by the top-bar dropdowns (including Family Care Share Donut, Shwetha Category Breakdown, Mother & Father Breakdown, Verifiable Evidence Ledger, and Week-of-Month Utilization).
- **Indigo (`Overall Data`):** Panels constructed on multi-year history or live account snapshots (Forecasts, Multi-Year Trends, K-Means, Credit Health, CFP Advisory, Account Balances, Multi-Year Family Care Timeline, Shwetha All-Time Cumulative Trajectory, 24-Month Income Utilization Split, IT Layoff Survival Runway, Pay-Yourself-First Salary Blueprint, and 24-Month Savings Step-Up Curve).

## 7. Family Care & Support Transparency Rules
- **Zero Double-Counting:** Internal `Transfer` rows are always excluded from Family Care totals (e.g., credit card bill settlements between accounts).
- **Strict 3-Field Matching:** Every transaction is matched strictly across **Category, Description, and Payee** using profile-configured `family_members` keywords (excluding `Account` payment instruments and free-text `Note` to prevent false positives) and tags each Evidence Ledger row with `matched_in`.
- **Net Direct Care & Loan Separation:** Non-loan direct care is computed **net of returns** (`Outflows − Returned Inflows`, e.g., returned `Family Needs` amounts are subtracted and shown transparently as `Gross − Returned = Net`). `Loan To` / `Loan From` transactions are tracked in a dedicated **Loan To vs. Loan From Timeline** chart, and strictly primary-member transactions are summarized in an exportable `(Account, Category, Kind & Insight)` Aggregated Summary table with an **Exclude Loan To / Loan From** checkbox.
- **Evidence Ledger Filter & Export Behavior:** Defaults to **All Family** (exports all family unless a specific member pill is selected, in which case only that member is exported).
