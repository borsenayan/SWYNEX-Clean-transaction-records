# SWYNEX Clean Transaction Records

Task 1 of the SWYNEX Technologies Data Analyst Internship (simulated retail profitability project).

**Data notice:** `retail-sales-raw.csv` is a synthetic practice file supplied by SWYNEX. Every extra test file in `validation/test_inputs/` was created by me and is also synthetic. The repository holds no passwords, API keys, real customer records or confidential files.

## Goal

Inspect duplicate order IDs, invalid dates and missing prices in the raw file. Then produce a clean CSV and a quality log, backed by validation evidence.

## Folder layout

| Path | What it is |
|---|---|
| `data/raw/retail-sales-raw.csv` | Original input (525 rows, 8 fields). Never modified. |
| `src/clean_transactions.py` | The cleaning pipeline |
| `src/run_validation.py` | Runs all validation cases and writes the results file |
| `output/retail_sales_clean.csv` | Clean CSV (483 rows, 9 columns) |
| `output/quarantine.csv` | Rows removed from the clean file with the reason (17 rows) |
| `output/quality_log.csv` | Row level quality log of every change (50 entries) |
| `output/reconciliation.csv` | Row count reconciliation and summary metrics |
| `validation/validation-results.csv` | Seven validation cases with expected result, observed result and evidence |
| `validation/evidence/` | Raw console output saved from each test run |
| `validation/test_inputs/` | Small synthetic input files used by the tests |

## Setup and how to reproduce

Requirements: Python 3.9 or newer and pandas.

```
pip install -r requirements.txt
python src/clean_transactions.py --input data/raw/retail-sales-raw.csv --output output
python src/run_validation.py
```

The first command rebuilds everything in `output/`. The second reruns all validation cases and rewrites `validation/`. The program exits with code 0 on success and code 2 when the input is missing or empty.

## Workflow (original to output)

1. Read the raw file as text so that order IDs and numbers are not silently changed.
2. Remove exact duplicates (all 8 fields identical). The first copy is kept.
3. Flag any order ID that is shared by rows with different content. Both rows are kept and flagged.
4. Trim and standardise `region` and `category` labels (for example `home ` becomes `Home`).
5. Quarantine rows that break a rule: invalid date, missing or invalid unit price, invalid quantity, invalid unit cost, invalid returned flag or missing order ID.
6. Add `line_revenue = quantity x unit_price` for accepted rows that were not returned.
7. Reconcile: input rows must equal clean rows plus duplicates removed plus quarantined rows.

## Results on the supplied file

| Metric | Value |
|---|---|
| Input rows | 525 |
| Exact duplicates removed (25 order IDs appeared twice) | 25 |
| Unique rows after de-duplication | 500 |
| Quarantined rows | 17 |
| Of which invalid date (`invalid-date` text) | 10 |
| Of which missing unit price | 8 |
| Rows with both problems (counted once in the 17) | 1 |
| Clean rows | 483 |
| Clean rows that were returned (no line revenue) | 39 |
| Clean rows with line revenue | 444 |
| Total line revenue | 699,180 |
| Reconciles | Yes (525 = 483 + 25 + 17) |

All 25 repeated order IDs were exact copies, so no conflicting duplicates exist in this file. Eight category labels were lower case (for example `home`) and were standardised.

## Validation

Seven cases are recorded in `validation/validation-results.csv`. The status is set by code that compares observed output with the expected result, not typed by hand.

| ID | Case | Result |
|---|---|---|
| T01 | Normal input, the supplied file | PASS |
| T02 | Missing input file | PASS |
| T03 | Constraint violation (zero or negative quantity, negative price, bad returned flag, impossible date) | PASS |
| T04 | Empty file (0 bytes) | PASS |
| T05 | Header only file | PASS |
| T06 | Duplicate order IDs (exact copy, same amounts with a new ID, same ID with different content) | PASS |
| T07 | Label trimming and missing unit price | PASS |

For T01 the expected counts come from a separate plain `csv` module check inside `run_validation.py`, so the pipeline is not graded against itself.

## Assumptions and decisions

* A duplicate means all 8 fields are identical. Rows that only share amounts are distinct transactions and are kept.
* De-duplication runs before quarantine, so a repeated bad row is counted once as a duplicate and once as a quarantined row.
* Dates must follow `YYYY-MM-DD` and be real calendar dates.
* A missing price is not guessed or filled in. The row is quarantined so that no profit figure is built on a made up price.
* Returned rows stay in the clean file because they are real transactions. Their `line_revenue` is left blank because the guide asks for revenue on non returned records only.
* Category and region labels are converted to Title Case. The four regions and four categories in the data are treated as the full list.
* Quarantined rows are kept in `quarantine.csv` for review and are not deleted from history.

## Limitations

* Row level rules only. The script does not detect outliers in `unit_cost` or `unit_price` or check that cost is below price.
* A repeated order ID with different content is flagged but not resolved. A person would need to decide which version is correct.
* Only one date format is accepted. Other formats such as `05/01/2026` are quarantined, not converted.
* The data is synthetic, so the results show the method and not real business performance.
