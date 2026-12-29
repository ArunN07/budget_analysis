# Financial Domain Rules & Edge Cases

These rules come from a real 13-year ledger and **must be preserved**. They hold for every data source. Categories named here are examples; what a category means is decided by the profile of the open source.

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
    Q5 -->|Yes| REF[kind: refund<br/>Taken off the payment it belongs to]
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
| `refund` | Inflows in a category whose all-time total is net spending | Taken off the payment they belong to (`Transaction.returned`) |
| `capital` | Inflows in `financing_categories` (`Loan`) or Savings-pillar categories (`Investments`, `Chits`, `LIC Premium`) | Excluded from income; shown on the Total Income card |

### Totals
- **Income** is earned money only. Override the automatic choice with `income_categories` or `financing_categories` in `data/profile.json`.
- **Expense** is what payments really cost you, after refunds and without what a bank loan paid. It includes EMIs and money moved to savings.
- **Net Savings** = Income − (Expense − money moved to savings). **Savings Rate** = Net Savings ÷ Income.
- **Refunds and reimbursements** lower the payment they belong to, in the month of that payment, so no month, payee, or category can cost less than zero. `_match_refunds()` looks for the same text and amount, then the same description and payee, the same description, the same payee, and at last the latest payment of the category. An advance is matched with later payments. Totals over the whole ledger do not change. A list of payments shows both rows and says what came back.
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
- **Sky-Blue (`Filtered: <Year · Month · Account>`):** Panels dynamically filtered by the top-bar dropdowns (including Family Care Share Donut, main person's Category Breakdown, Mother & Father Breakdown, Verifiable Evidence Ledger, and Week-of-Month Utilization).
- **Indigo (`Overall Data`):** Panels constructed on multi-year history or live account snapshots (Forecasts, Predictions, Values & Purpose, Year × Month Heatmap, Multi-Year Trends, K-Means, Credit Health, CFP Advisory, Account Balances, Multi-Year Family Care Timeline, main person's All-Time Cumulative Trajectory, 24-Month Income Utilization Split, IT Layoff Survival Runway, Pay-Yourself-First Salary Blueprint, and 24-Month Savings Step-Up Curve).

## 8. Family Care & Support Transparency Rules
- **Zero Double-Counting:** Internal `Transfer` rows are always excluded from Family Care totals (e.g., credit card bill settlements between accounts).
- **A person's name is always a search word,** next to the words the user entered. After a rename the old name stays a search word, because the records still use it. Settings shows how many payments were found for each person.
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
- **Which debts count** (Settings → Debts with People, `app/debt_filter.py`): a personal loan counts when the rule of the person (`debt_rules`: start day, conditions that must all be true, or never) and the query for everybody (`debt_query`) both accept it. Without them, all entries count. The others are left out of every debt figure (`Transaction.left_out`; use `is_debt`), but they stay personal loans: they never become spending or income, and account balances, net worth, and the Transaction Ledger do not change.
- **The query** follows Splunk: `=`, `==`, `!=`, `<`, `>`, `<=`, `>=`, `IN (...)`, `AND`, `OR`, `NOT`, brackets, and `*` in a text. AND is stronger than OR. Texts ignore upper and lower case. `Amount` has no minus sign, and `_time` is the day in seconds (UTC). An entry without a note fits `Note!="..."`; Splunk itself may drop it. The query is parsed and never run as code.
- **What you owe** (`build_owed()`): everybody whose balance is below zero. A row starts with the entry after which you were never even again, so borrowed minus paid back is exactly the open balance of the Family Ledger. Bank loans and cards are not part of it.
- **Instalment plan:** entries whose note contains "installment" in at least four of the last six months. The usual amount is the median month. When a plan runs, all advice must support it and must not ask for a new one.
- **Passed on:** the same note goes out and comes back at least three times in similar totals. It is neither lending nor an investment.
- Balances are "by your records". Gifts and missing entries can change them.

## Loans With a Bank
- **Terms come first.** Tenure, first EMI, rate, amount, and balance are in `loan_terms` in the profile. `loan_status()` works out the rest: tenure gives the end and the balance, amount and tenure give the rate, a balance gives the end.
- `build_emi_outlook()` is the only source for running loans. Every page reads end, balance, and rate from there; never estimate them again.
- An entered balance belongs to its month and goes down with every EMI after it. Fees and part payments (below a quarter of the EMI) are not EMIs.
- Without terms, an end is estimated only if the amount is on record. Otherwise it stays unknown. Mark every estimate, and say when figures do not fit each other.
- A month without an EMI between the first and the last one is shown as a gap. It can be a missed payment or a missing entry, so do not call it a default.

## Loans and What They Paid For
- **An investment is worth its price, and EMIs are the cost of the loan.** Never add EMIs, or a part of them, to an investment. They belong on the loan pages.
- **How to record a purchase that a bank paid:** two entries on that day, in the same account. The amount received in the category of the EMIs, and the same amount paid for the investment. No balance changes.
- **The bank's money is not your spending.** Payments to the linked investment within `loan_use_days` after the loan arrived are marked with `financed`, first the one of the same size, then by date. They count in the price, but not in spending, savings, averages, or forecasts. Your EMIs are the spending. Counting both would count the purchase twice.
- **One loan can have two names.** Money received under another name belongs to the loan whose EMIs begin after it, if the names share a telling word or the user linked that loan to the same thing.
- `link_loans()` finds the investment by the telling words that both names share. General words (`loan_filler` in the rules) do not count, unless nothing else is left. The user's own link (`loan_assets`) always wins. A loan for a wedding or a trip can be linked too; it does not become an investment.
- **When the purchase is not recorded,** the price is too low. Say so, show no return, and explain the two entries. Do not invent the amount in any total.
- `split_emis()` works back from today's balance to divide the recorded EMIs into loan and interest. Without a balance, both stay unknown.

## One-Time or Regular
- `mark_one_time()` decides once for all pages. A payment from `one_time_min` on is one-time when it does not come back: not in enough other months around it, not at a similar size, and not in three years in a row. Payments of one event, such as a trip, count together.
- Health, insurance, tax, fees, and legal costs always count as coming back.
- The user's mark (`payment_marks`) wins over every rule.
- **Never spread a single purchase over a year and call it a monthly cost.** Plans and averages use `t.once` and one row "One-time purchases" with the median of up to four years.
- A yearly bill needs three sightings, or two and a word such as "annual" or "premium".

## Rules and Assumptions
- Every limit, percentage, and word list is declared in `app/rules.py` and shown in Settings. Read it with `profile.rule(key)`. A number inside a calculation that a user could disagree with belongs there.
- Limits in money follow the currency (`profile.scaled()`).

## Goal Planner
- Every number is an input: target, years, return and its range, raises, price rise, savings so far, one-time purchases per year, and limits per category. Loan terms are shared with all pages. Defaults are only a starting point. Never hard-code a target.
- **Never cut:** loans, health, insurance, obligations, and contracts (the same payee about once a month with hardly any change). The user's own limit wins over every rule except for policies.
- **How much can be cut:** the lowest full year of the last four, brought to today's prices, inside the range of the group (`cut_…` in the rules). Cuts start with luxuries, then wants, faith and giving, needs, and family support last. The plan takes the smallest cut that is enough.
- **No plan on debt:** every month must pay for itself. If the smallest cut for the goal would leave a month short, the cut is larger. If even every cut does, the answer is no. Missing money costs loan interest in the comparison without a change.
- A loan without a known balance is paid for the whole time. Say so, and ask for the balance. Estimates are marked.
- Premiums and EMIs do not rise with prices; everything else does. Money lent to people counts only when an instalment plan runs.
- Always show what happens with a lower return and with smaller raises. Say no when the answer is no, and show what else could give way.
- **Solutions on other pages** (`_pages()`) come from the same plan. Add a sentence only with a condition, never name quiet topics, and show nothing while no goal is saved.

## ML Lab
- **One question for nine methods:** will next month's living cost be 20% above the middle month of the year before? The question, the facts, and the logistic model come from `month_risk_data()`, so the Month Clock and the lab always agree. The only chance to plan with is the one of `build_month_risk()`.
- **Fair test:** every method learns only from months before the ones it predicts, and learns again every 12 months (the logistic model every 3). Scaling uses the known months only.
- **Beats chance:** the best of nine may be lucky. The limit is what the best of nine reaches in 95% of cases when the same months are shifted in time, and the error must be smaller than with the plain share of costly months. The logistic model was chosen before the contest and only has to pass the test of the Month Clock.
- **No skill is a result:** then every note says so and leads to a cushion, not to a prediction.
- **One sentence per chart** (`_says()`): what it means in the user's own money, marked "You can use this", "Only to look at", or "How it works". The mark follows the test, never the look of the chart. Shown and recommended is the best method that passed; one that only scored higher may have been lucky.
- **What makes a month costly:** each category against its own average of the year before, over the costly months of the last five years. The parts add up to the extra cost of an average costly month. This describes the past and predicts nothing.
- **Phases** (hidden Markov model) count only if they explain the months better than the same months in random order. **PCA** counts only above what random order reaches.
- **Reinforcement learning:** what is owed stays owed. How bad a month without money is, is the rule `short_month_cost` in Settings. The learned rule is compared with an exact calculation.

## Economist's View
- Complete months only, without transfers and personal loans, and without the top-bar filters. Each block says what is missing when the history is too short.
- **Say how sure it is.** Results are Clear, Likely, or Not clear. A result inside its own range of error is reported as no change. Never turn an unclear result into advice.
- **Cost of living** = trend + yearly pattern + rest, and the three add up to the real month. Extreme months may not bend the first two. A surprise is a rest beyond three robust deviations.
- **Own prices:** only payees paid at least three times in both years with steady amounts. Money for people, trips, and worship is left out, because a larger allowance is a decision, not a price. A ledger has no quantities, so the text must say that a bigger basket looks like a higher price.
- **What moved spending** splits exactly into number and size of payments. Money put into savings is not spending here.
- **Reaction to income** uses overlapping years, so it counts only when it is strong and points the same way in both halves of the history.
- **Memory:** removing a trend creates correlation by itself. The limits come from the same months in random order, treated the same way.
- **Balances over time** are monthly averages counted back from today's balance. The end of a month is often the day after payday and looks too good.
- The healthy ranges of the vital signs are common rules of thumb. Notes never name quiet topics; charts and the table still list them.

## Life Since the Separation
- The kind (divorce or separation), the relation (wife, husband, or partner), the date, and the person come from `life_event` in `data/profile.json`. Text says "your wife"; the name appears only when `show_names` is on. If the stored name is no longer in the list of people, the person with the same relation is used. They must never appear in code, tests, or documents.
- **Before** is the 24 complete months before the month of the date. **After** is every complete month since. The month itself is left out.
- Living cost leaves out loan EMIs, savings, the case, and one-time purchases, which are shown apart. EMIs are shown apart, because a loan is a decision of its own.
- "Clearly higher" needs a rank test (p < 0.05) and a rise beyond 5% inflation a year. If one payment makes up more than 40% of the amount after, it is "Mostly one payment".
- **City rides** are recognised by `ride_words` in the profile. By default, autos, cabs, and app rides count as cab rides. BMTC, BMRCL, metro, and city or office buses are public transport. KSRTC, trains, and parking are left out. A pass or a card recharge is one payment, so ride counts for public transport are a lower limit.
- Activities are counted in days, not payments. More detailed records must not look like more trips.
- The page compares periods. It must not claim a cause, blame a person, or guess feelings. The user's own medical items are not named.
- The page is part of the full report, by the user's choice. Do not hide it or add warnings about sharing.

## Investment Review
- Returns are money-weighted (XIRR). Without a value for today, something that is still held has no return. "At least" means that more came back than went in while a part may still be held.
- The value of land with a loan is entered as the full price, and what is still owed is shown beside it. Its return compares the price paid, including the bank's part, with that value. Interest is a cost of the loan and is not in the return.
- A return above 40% a year is marked for checking and left out of the total, because a payment is probably missing.
- **Paid, not received:** names in `undelivered` (a tick in Settings) are money at risk, not land. They come first in the findings and the plan until the tick is removed.
- Advice must follow the data: a step or finding appears only while its condition is true. Add a test with changed data for every new one.
- A fund bought and sold on the same day is a switch, not a sale.
- Shares of income use earned income only. Money that people return and borrowed money are not income.
- Text judges decisions, not the person. It names no products and promises no returns.
