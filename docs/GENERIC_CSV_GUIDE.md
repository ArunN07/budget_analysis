# Generic CSV Import — Column Names & Format Guide

Use `⚙ → Import Generic CSV` to upload **any** bank statement or personal finance CSV into an isolated ledger (`data/imported_ledger.csv`) without affecting your BudgetPulse data or sync.

Ready-to-upload example files are available in [`examples/`](../examples/):
- [`examples/sample_generic_single_amount_usd.csv`](../examples/sample_generic_single_amount_usd.csv) — Single signed `Amount` column (USD, multi-account, 14 months)
- [`examples/sample_bank_statement_split_debit_credit.csv`](../examples/sample_bank_statement_split_debit_credit.csv) — Split `Withdrawal` / `Deposit` bank statement (`DD/MM/YYYY`, INR)

---

## 1. Required vs. Optional Columns

You can use **any** header names and map them in the Import modal dropdowns, or use any of the **auto-detected aliases** below so columns pre-fill automatically (case-insensitive; exact match first, then substring match):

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
- **DMY (India / Europe):** `DD/MM/YYYY`, `DD-MM-YYYY`, `DD/MM/YY`, `DD-MMM-YYYY` (`15-Jan-2025`), `DD MMM YYYY`
- **MDY (US):** `MM/DD/YYYY`, `MM-DD-YYYY`, `MM/DD/YY`, `MMM DD, YYYY` (`Jan 15, 2025`)

> **Tip:** For `DD/MM/YYYY` bank statements (e.g. `05/01/2026` = Jan 5), select **Date Format → `DD/MM/YYYY`** in the Import modal so ambiguous dates are parsed unambiguously.

---

## 3. Supported Amount Formats

- **Currency symbols & commas** are stripped automatically (`$1,250.50`, `₹24,000.00`, `€85.00`, `£12.99`).
- **Accounting parentheses** parse as negative: `(145.50)` → `-145.50`.
- **Single Amount mode:** Positive = **Income**, Negative = **Expense**. Check **Invert Amount Sign** if your bank exports expenses as positive numbers.
- **Split Debit / Credit mode:** Net amount is computed as `Credit − Debit` (positive numbers in `Withdrawal`/`Debit` become negative expenses).

---

## 4. Special Category & Account Keywords (Automatic Analytics Mapping)

- **Transfers** *(excluded when "Exclude Transfers" is enabled)*: `Transfer`, `Internal Transfer`, `Credit Card Payment`, `CC Payment`, `Self Transfer`
- **Personal Loans** *(populates Loan Analytics & Borrower Loyalty)*: `Loan To` (money lent, negative) and `Loan From` (money returned, positive)
- **4-Pillar Auto-Classification (`Needs · Wants · Luxury · Savings`)**:
  - **Savings:** `investment`, `saving`, `mutual`, `stock`, `etf`, `sip`, `401k`, `ira`, `fd`, `ppf`, `nps`, `lic`, `chit`
  - **Luxury:** `trip`, `vacation`, `travel`, `shopping`, `gadget`, `dining`, `hotel`, `entertainment`, `movie`, `party`, `luxury`, `jewel`
  - **Wants:** `outside food`, `restaurant`, `coffee`, `snacks`, `gift`, `subscription`, `hobby`, `personal expense`, `charity`, `transaction fee`
  - **Needs:** All other expense categories (`Rent`, `Groceries`, `Utilities`, `Medical`, `Insurance`, `Education`, etc.)
- **Credit Card Detection:** Any `Account` name containing `credit` or `card` (e.g. `Amex Credit Card`, `HDFC Card`) is automatically tagged as a Credit Card account.

---

## 5. Switching Back to BudgetPulse

Your BudgetPulse files (`data/budgetpulse_full_export.csv` and `data/account_initial_balances.csv`) are never modified by generic CSV imports. Open `⚙ → Data Source & Currency` anytime to switch between **BudgetPulse (Live Sync)** and **Imported Generic CSV** and select your currency preset (`INR ₹`, `USD $`, `EUR €`, `GBP £`).
