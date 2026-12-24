# Settings, Files, Columns, and New Sources

Everything you can change is on one page: **Settings** in the menu (or `⚙ → Settings`). Each change is saved at once, and the page stays where it is.

| Part | What you decide there |
|---|---|
| **Data** | Load files, match columns, open or remove a source |
| **Goal** | Target, years, return, raises, and prices |
| **Loans** | Tenure, first EMI, and rate, and which investment the loan paid for |
| **Investments** | Today's price, and what you paid for but have not received |
| **One-Time and Regular** | Correct what the app takes for a one-time purchase or a yearly bill |
| **Categories** | What each category means, how much a goal may cut it, and account balances |
| **You and Your Family** | People and their relation to you, names on or off, a divorce or separation, your values, currency, and hidden pages |
| **Rules and Words** | Every limit, percentage, and word list used in the calculations |

## Data

Every source has its own ledger, categories, people, and balances, so opening or removing one never changes another. BudgetPulse is one of the sources and keeps its live sync.

## How to load a file
1. Choose or drop a CSV, TSV, Excel (.xlsx), or JSON file of up to 60 MB. It stays on this computer.
2. Check the columns. The left side lists the columns of your file and the right side the final columns. Change a list, or click a column and then its place.
3. Look at the preview: totals, first rows, and warnings change with every choice.
4. Load it as a new data set, or add it to one you have. Rows that are there already are skipped; two equal payments inside one file are both kept.
5. Correct what your categories mean, the accounts, and the people.

Sample files: [`sample_generic_single_amount_usd.csv`](../examples/sample_generic_single_amount_usd.csv) and [`sample_bank_statement_split_debit_credit.csv`](../examples/sample_bank_statement_split_debit_credit.csv).

---

## 1. The Final Columns

Any header names work. These are found without help (whole words, any case). Lines above the header, such as the bank's address, are skipped.

| Final column | Needed? | Usual names | If it is missing |
|---|---|---|---|
| **Date** | **Yes** | `Date`, `Txn Date`, `Transaction Date`, `Posted Date`, `Value Date` | The row is skipped and counted |
| **Amount** | **Yes**, in "one amount" and "Dr / Cr" files | `Amount`, `Transaction Amount`, `Net Amount`, `Amt` | The row is skipped if the text is not a number |
| **Money out / Money in** | **One of them**, in split files | `Debit`, `Withdrawal`, `Paid Out` / `Credit`, `Deposit`, `Paid In` | `0.00` |
| **Direction (Dr / Cr)** | **Yes**, in "Dr / Cr" files | `Dr / Cr`, `Type`, `Transaction Type` with values such as `DR`, `CR`, `Debit`, `Credit` | The row is skipped and counted |
| **Balance after the payment** | No | `Closing Balance`, `Running Balance`, `Balance` | The balance is the sum of the rows until you enter it under "Your accounts today" |
| **Account** | No | `Account Name`, `Account`, `Wallet`, `Bank`, `Card` | One account with the name you enter |
| **Category** | No, but most charts use it | `Category`, `Group`, `Tag`, `Label`, `Type` | `Income` or `Uncategorized` |
| **Description** | No | `Description`, `Narration`, `Particulars`, `Details`, `Memo` | The category |
| **Payee** | No | `Payee`, `Merchant`, `Vendor`, `Beneficiary` | `(No Payee)` |
| **Note**, **Reference** | No | `Note`, `Remarks`, `Comment` / `Cheque No`, `Ref No` | Blank |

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
- **Unreadable amounts or dates** are skipped and counted in the preview; the rest of the file still imports.
- **Accounting parentheses** parse as negative: `(145.50)` → `-145.50`.
- **Single Amount mode:** Positive = **Income**, Negative = **Expense**. Tick **turn the sign around** if your bank exports expenses as positive numbers.
- **Split Debit / Credit mode:** Net amount is computed as `Credit − Debit` (positive numbers in `Withdrawal`/`Debit` become negative expenses).

---

## 4. What Automatic Means for Categories

These words decide until you choose something else in Settings, under Categories. You can also change the words themselves under Rules and Words.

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

## 5. For Developers: Adding a Setting

- **A limit or word list:** add one `Rule` to `RULES` in `app/rules.py` and read it with `profile.rule(key)`. The Settings page, checks, and reset come from that list.
- **A new part of the page:** add a class with `read()` and `change()` and one line in `build_settings_router()` (`app/settings_api.py`), and a drawing function in `PARTS` (`settings_tab.js`).

---

## 6. For Developers: Adding a Source or a Format

The layers know each other only through small interfaces:

| Part | Role | Pattern |
|---|---|---|
| `app/ingest/readers.py` | One reader per file format. Add a class with `can_read()` and `read()` to `READERS` | Strategy |
| `app/ingest/fields.py` | The list of final columns. The mapping page is built from it | Single source of truth |
| `app/ingest/mapping.py`, `normalize.py` | Suggest a mapping; apply it | Pure functions |
| `app/sources/base.py` | `LedgerSource` plus the optional abilities `Syncable`, `Removable`, `EditableAccounts` | Interface segregation |
| `app/sources/budgetpulse.py`, `uploads.py` | The implementations | Adapter, Repository |
| `app/sources/registry.py` | Lists all sources | Registry |
| `app/session.py` | The open source, its profile, and the engine | Facade |
| `app/jobs.py` | Runs a sync in the background | Background job |

**A new live connection:** write a `LedgerSource` with `files`, `profile_path`, and `sync(full, progress)`, and add it to `FixedSources(...)` in `default_registry()`. The sync button, the progress message, and the source card appear by themselves; nothing else changes.

Data set folder: `data/datasets/<id>/` with `ledger.csv`, `balances.csv`, `profile.json`, and `dataset.json` (name, files, mappings, accounts). The open source is stored in `data/active_source.json`. A `data/imported_ledger.csv` from an older version appears as "Imported CSV".
