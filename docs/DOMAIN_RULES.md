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
    Q3 -->|No| EXP[kind: expense<br/>4-Pillar Segregation]
    Q3 -->|Yes| Q4{Borrowed, or withdrawn<br/>from savings?}
    Q4 -->|Yes| CAP[kind: capital<br/>Shown separately · Never income]
    Q4 -->|No| Q5{Category is<br/>mostly spending?}
    Q5 -->|Yes| REF[kind: refund<br/>Reduces that spending]
    Q5 -->|No| INC[kind: income<br/>Income Drilldown & Cashflow]

    EXP --> B1[Savings & Investments<br/>Investments · Chits · LIC Premium · Father's Business]
    EXP --> B2[Luxury<br/>Trip · Shopping · Gadgets · Ornaments]
    EXP --> B3[Wants<br/>Outside Food · Gift · Personal · Dharma · Fees]
    EXP --> B4[Needs<br/>Household · Family · Medical · EMI/Loan · Insurance]
```

| Kind | Categories | Default in Operating Budget |
|---|---|---|
| `transfer` | `Transfer` | Excluded (`exclude_transfers=true`) |
| `loan` | `Loan To`, `Loan From` | Excluded (`exclude_loans=true`) |
| `income` | Other inflows (`Salary`, `Interest`, `Gift`, ...) | Included as income |
| `expense` | Non-transfer/loan with `amount < 0` | Included as spending |
| `refund` | Inflows in a category whose all-time total is net spending | Subtracted from that category's spending |
| `capital` | Inflows in `financing_categories` (`Loan`) or Savings-pillar categories (`Investments`, `Chits`, `LIC Premium`) | Excluded from income; shown on the Total Income card |

### Totals
- **Income** is earned money only. Override the automatic choice with `income_categories` or `financing_categories` in `data/profile.json`.
- **Expense** is net of refunds and includes EMIs and money moved to savings.
- **Net Savings** = Income − (Expense − money moved to savings). **Savings Rate** = Net Savings ÷ Income.
- **Drilldown leaves** are net of refunds. A refund is applied to the closest match first (same description, payee, and note), then falls back within its category. A category whose refunds exceed its spending in the period is hidden from the chart but still counted in the total.
- **Current month:** "Last 12 months", forecasts, and the default view use complete months only. Projections start from net worth at the end of the last complete month.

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
- Keywords of up to 4 letters match whole words only, so `lic` matches `LIC Premium` but not `Health Policy`. The same pillars are used in every module.
- **Needs:** All remaining essential living, family, medical, insurance, utility, transportation, and EMI/Loan obligations.

## 5. Losses, Wealth & Runway
- **Losses and fees are net of refunds.** For cards, the loss is capped at the overall net loss, because refunds often arrive in another account.
- **Net Wealth Deployed** = Savings-pillar contributions − withdrawals. It is based on amounts paid in, not market value, and is the starting point for FI progress and the 5-year projection.
- **Emergency runway** = liquid cash ÷ average monthly Needs. The CFP and IT Shield panels use the same figure.

## 6. Borrower Debt Return Loyalty
- Always computed on the **All-Time Ledger** (respecting Account filter) so multi-month loans remain accurate even when viewing a single month.
- **Net Lenders Excluded:** Counterparties where `returned > lent * 1.15` and `returned - lent > ₹10,000` (people who lent to you) are not borrowers and are excluded from the Borrowers table.
- **Return Rate Cap:** Borrower return rate is capped at `100.0%`.

## 7. Panel Scope Highlighting
- **Sky-Blue (`Filtered: <Year · Month · Account>`):** Panels dynamically filtered by the top-bar dropdowns (including Family Care Share Donut, Shwetha Category Breakdown, Mother & Father Breakdown, Verifiable Evidence Ledger, and Week-of-Month Utilization).
- **Indigo (`Overall Data`):** Panels constructed on multi-year history or live account snapshots (Forecasts, Predictions, Values & Purpose, Year × Month Heatmap, Multi-Year Trends, K-Means, Credit Health, CFP Advisory, Account Balances, Multi-Year Family Care Timeline, Shwetha All-Time Cumulative Trajectory, 24-Month Income Utilization Split, IT Layoff Survival Runway, Pay-Yourself-First Salary Blueprint, and 24-Month Savings Step-Up Curve).

## 8. Family Care & Support Transparency Rules
- **Zero Double-Counting:** Internal `Transfer` rows are always excluded from Family Care totals (e.g., credit card bill settlements between accounts).
- **Strict 3-Field Matching:** Every transaction is matched strictly across **Category, Description, and Payee** using profile-configured `family_members` keywords (excluding `Account` payment instruments and free-text `Note` to prevent false positives) and tags each Evidence Ledger row with `matched_in`.
- **Net Direct Care & Loan Separation:** Non-loan direct care is computed **net of refunds** (`Gross − Returned = Net`). A member's own income (e.g., `Father's Income`) is not a return. Bank loans for family events are shown separately (borrowed and repaid) and excluded from care in both directions, because the spending they funded is already counted. `Loan To` / `Loan From` transactions are tracked in a dedicated **Loan To vs. Loan From Timeline** chart, and strictly primary-member transactions are summarized in an exportable `(Account, Category, Kind & Insight)` Aggregated Summary table with an **Exclude Loan To / Loan From** checkbox.
- **Evidence Ledger Filter & Export Behavior:** Defaults to **All Family** (exports all family unless a specific member pill is selected, in which case only that member is exported).
- **Circle of Care** shows every family member with recorded support. Distance, size, and ticks use the last 12 months. Somebody whose last support is older stays visible on the outer ring, with the month and the all-time total.

## 9. Predictions
- All panels share one forecast. It excludes transfers and personal loans, and it assumes no new borrowing and no investment withdrawals.
- A model is chosen on older months and scored on newer ones. The dashboard shows the score, including when the likely range held less often than intended.
- A prediction without skill is not shown as a prediction. The high-spend month risk currently reports history for this reason.
- Expected loan recovery is scaled by how last year's estimate compared with what really came back.

## 10. Values, Purpose & Advice
- Each category maps to one value. `Home & Living` and `Responsibility` (EMIs, rent, tax) are not choices, so they do not count toward value shares.
- Money EQ scores show their formula and evidence. They describe money habits, not a person.
- Purpose text reflects; it never judges. It must say that money cannot show time, presence, or love.
- `quiet_topics` in `data/profile.json` (by default divorce, legal, funeral, and bribe) never appear in advice text. They still appear in ledgers and charts. The one exception is the page Life Since the Separation.
- Advice covers cash flow, order of steps, and questions to ask. It does not recommend products or give tax or legal advice.

## What a Payment Really Was
- A category cannot say everything. `Transaction.meaning` holds the life value of one payment and wins over the category (`meaning_of()`). `Transaction.care` marks treatment.
- **Rules in the profile (`meanings`)** come first: `contains`, `categories`, `except`, `near` (within two days of a payment with that text), `value`, and `care`. They are private: never copy names of clinics, places, or people into code, tests, or documents.
- **Pilgrimages:** payments to one place with gaps of up to three days are one trip. It counts as Faith & Devotion when one of its payments names something devotional, when its place is also a Pilgrimage destination, or when a temple that is not visited from home was paid on those days. Work trips never count.
- **Treatment** counts as Health everywhere. Life Since the Separation shows it on its own. The user has chosen to show it openly in the app and in every export.

## Money With People
- `Loan To` is lending only while the person owes you. Money sent to somebody you owe is a repayment, and money from somebody who owes you is a return (running balance per person).
- **Instalment plan:** entries whose note contains "installment" in at least four of the last six months. The usual amount is the median month. When a plan runs, all advice must support it and must not ask for a new one.
- **Passed on:** the same note goes out and comes back at least three times in similar totals. It is neither lending nor an investment.
- Balances are "by your records". Gifts and missing entries can change them.

## Life Since the Separation
- The date and the person come from `life_event` in `data/profile.json`. They must never appear in code, tests, or documents.
- **Before** is the 24 complete months before the month of the date. **After** is every complete month since. The month itself is left out.
- Living cost leaves out loan EMIs, savings, and the case. EMIs are shown apart, because a loan is a decision of its own.
- "Clearly higher" needs a rank test (p < 0.05) and a rise beyond 5% inflation a year. If one payment makes up more than 40% of the amount after, it is "Mostly one payment".
- **City rides:** autos, cabs, and app rides count as cab rides. BMTC, BMRCL, metro, and city or office buses are public transport. KSRTC, trains, and parking are left out. A pass or a card recharge is one payment, so ride counts for public transport are a lower limit.
- Activities are counted in days, not payments. More detailed records must not look like more trips.
- The page compares periods. It must not claim a cause, blame a person, or guess feelings. The user's own medical items are not named.
- The page is part of the full report, by the user's choice. Do not hide it or add warnings about sharing.

## Investment Review
- Returns are money-weighted (XIRR). Without a value for today, something that is still held has no return. "At least" means that more came back than went in while a part may still be held.
- The value of land with a loan is entered minus what is still owed. Its return then also counts the money received from the lender and every EMI paid. Without this, the return of land bought on a loan looks far too high.
- A return above 40% a year is marked for checking and left out of the total, because a payment is probably missing.
- **Paid, not received:** names in `undelivered` (a tick on the page) are money at risk, not land. They come first in the findings and the plan until the tick is removed.
- Advice must follow the data: a step or finding appears only while its condition is true. Add a test with changed data for every new one.
- A fund bought and sold on the same day is a switch, not a sale.
- Shares of income use earned income only. Money that people return and borrowed money are not income.
- Text judges decisions, not the person. It names no products and promises no returns.
