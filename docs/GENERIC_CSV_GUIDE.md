# Generic CSV Import — Column Names & Format Guide

Use `⚙ → Import Generic CSV` to upload **any** bank statement or personal finance CSV into an isolated ledger (`data/imported_ledger.csv`) without affecting your BudgetPulse data or sync.

Ready-to-upload example files are available in [`examples/`](../examples/):
- [`examples/sample_generic_single_amount_usd.csv`](../examples/sample_generic_single_amount_usd.csv) — Single signed `Amount` column (USD, multi-account, 14 months)
- [`examples/sample_bank_statement_split_debit_credit.csv`](../examples/sample_bank_statement_split_debit_credit.csv) — Split `Withdrawal` / `Deposit` bank statement (`DD/MM/YYYY`, INR)

---

## 1. Required vs. Optional Columns

You can use **any** header names and map them in the Import modal dropdowns, or use any of the **auto-detected aliases** below so columns pre-fill automatically (case-insensitive; exact match first, then whole words; `Value Date` is never taken as an amount):

| Field | Required? | Auto-Detected Column Name Hints | Fallback if Omitted / Blank |
|---|---|---|---|
| **Date** | **Yes** | `Date`, `Txn Date`, `Transaction Date`, `Value Date`, `Posted Date` | Row is skipped if invalid/blank |
| **Amount** *(Single mode)* | **Yes** *(Single mode)* | `Amount`, `Amt`, `Value`, `Net Amount`, `Transaction Amount` | `0.00` |
| **Debit** *(Split mode)* | **Yes** *(Debit or Credit)* | `Debit`, `Withdrawal`, `Outflow`, `Dr`, `Paid Out`, `Spent` | `0.00` (subtracted as expense) |
| **Credit** *(Split mode)* | **Yes** *(Debit or Credit)* | `Credit`, `Deposit`, `Inflow`, `Cr`, `Paid In`, `Received` | `0.00` (added as income) |
| **Category** | Optional | `Category`, `Cat`, `Type`, `Group`, `Tag` | `"Income"` (`>= 0`) or `"Uncategorized"` (`< 0`) |
| **Description** | Optional | `Description`, `Narration`, `Particulars`, `Details`, `Memo`, `Title` | Falls back to `Category` |
| **Account** | Optional | `Account Name`, `Account`, `Wallet`, `Bank`, `Card` | Uses **Default Account Name** (`Primary Account`) |
| **Payee / Merchant** | Optional | `Payee`, `Merchant`, `Counterparty`, `Vendor`, `Beneficiary` | `(No Payee)` |
| **Note** | Optional | `Note`, `Notes`, `Remarks`, `Comment` | Blank (`(No Note)` in 4-level drilldown) |

---

## 2. Supported Date Formats

ISO or space-separated timestamps (e.g. `2025-03-14T10:30:00Z` or `14/03/2025 09:15:00`) are stripped automatically to the date portion.

- **ISO / YMD (Recommended):** `YYYY-MM-DD`, `YYYY/MM/DD`
- **DMY (India / Europe):** `DD/MM/YYYY`, `DD-MM-YYYY`, `DD.MM.YYYY`, and 2-digit years
- **MDY (US):** `MM/DD/YYYY`, `MM-DD-YYYY`, and 2-digit years
- **Named months (any case):** `15-OCT-2025`, `15-Jan-25`, `15 January 2025`, `Jan 15, 2025`, with an optional weekday

> **Auto-Detect** looks at the whole column. One date such as `25/01/2026` settles the order for every row. If every date is ambiguous, it uses MM/DD for USD and DD/MM otherwise, and shows a warning. A file that mixes both orders is rejected.

---

## 3. Supported Amount Formats

- **Currency symbols & commas** are stripped automatically (`$1,250.50`, `₹24,000.00`, `Rs. 500`, `€85.00`).
- **European numbers** (`1.250,50`) are detected from the column, and `;`, tab, and `|` separated files are supported.
- **`Dr` / `Cr` suffixes and trailing minus signs** set the sign (`1,200.00 Dr` → `-1200.00`).
- **Unreadable amounts or dates** are skipped and counted in the import message; the rest of the file still imports.
- **Accounting parentheses** parse as negative: `(145.50)` → `-145.50`.
- **Single Amount mode:** Positive = **Income**, Negative = **Expense**. Check **Invert Amount Sign** if your bank exports expenses as positive numbers.
- **Split Debit / Credit mode:** Net amount is computed as `Credit − Debit` (positive numbers in `Withdrawal`/`Debit` become negative expenses).

---

## 4. Special Category & Account Keywords (Automatic Analytics Mapping)

- **Transfers** *(excluded when "Exclude Transfers" is enabled)*: `Transfer`, `Internal Transfer`, `Credit Card Payment`, `CC Payment`, `Self Transfer`
- **Personal Loans** *(populates Loan Analytics & Borrower Loyalty)*: `Loan To` (money lent, negative) and `Loan From` (money returned, positive)
- **Bank loans** (`Loan`, `Home Loan`, ...): money received is not income; repayments count as spending
- **Savings withdrawals and refunds:** inflows in Savings categories are not income, and inflows in spending categories reduce that spending
- **4-Pillar Auto-Classification (`Needs · Wants · Luxury · Savings`)**:
  - **Savings:** `investment`, `saving`, `mutual`, `stock`, `etf`, `sip`, `401k`, `ira`, `fd`, `ppf`, `nps`, `lic`, `chit`
  - **Luxury:** `trip`, `vacation`, `travel`, `shopping`, `gadget`, `dining`, `hotel`, `entertainment`, `movie`, `party`, `luxury`, `jewel`
  - **Wants:** `outside food`, `restaurant`, `coffee`, `snacks`, `gift`, `subscription`, `hobby`, `personal expense`, `charity`, `transaction fee`
  - **Needs:** All other expense categories (`Rent`, `Groceries`, `Utilities`, `Medical`, `Insurance`, `Education`, etc.)
- **Credit Card Detection:** Any `Account` name containing `credit` or `card` (e.g. `Amex Credit Card`, `HDFC Card`) is automatically tagged as a Credit Card account.

---

## 5. Switching Back to BudgetPulse

Your BudgetPulse files (`data/budgetpulse_full_export.csv` and `data/account_initial_balances.csv`) are never modified by generic CSV imports. Open `⚙ → Data Source & Currency` anytime to switch between **BudgetPulse (Live Sync)** and **Imported Generic CSV** and select your currency preset (`INR ₹`, `USD $`, `EUR €`, `GBP £`).
