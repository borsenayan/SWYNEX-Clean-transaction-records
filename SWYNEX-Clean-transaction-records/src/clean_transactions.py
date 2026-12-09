"""Clean transaction records for the SWYNEX retail profitability practice case.

Input : a CSV with the 8 fields order_id, date, region, category, quantity,
        unit_price, unit_cost, returned (synthetic practice data).
Output: retail_sales_clean.csv, quarantine.csv, quality_log.csv,
        reconciliation.csv (all written to the output folder).

The raw input file is only read. It is never modified.

Usage:
    python src/clean_transactions.py --input data/raw/retail-sales-raw.csv --output output
"""
import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

EXPECTED_COLUMNS = ["order_id", "date", "region", "category",
                    "quantity", "unit_price", "unit_cost", "returned"]
MISSING_TOKENS = {"", "nan", "null", "none", "n/a", "na"}
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class InputError(Exception):
    """Raised when the input file is missing, empty or has the wrong columns."""


def is_missing(value):
    return str(value).strip().lower() in MISSING_TOKENS


def valid_date(value):
    """Strict ISO date check: YYYY-MM-DD and a real calendar date."""
    text = str(value).strip()
    if not DATE_PATTERN.match(text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def to_number(value):
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def check_constraints(row):
    """Return the list of quarantine reasons for one row (empty list means valid)."""
    reasons = []
    if not valid_date(row["date"]):
        reasons.append("invalid_date")
    if is_missing(row["unit_price"]):
        reasons.append("missing_unit_price")
    else:
        price = to_number(row["unit_price"])
        if price is None or price <= 0:
            reasons.append("invalid_unit_price")
    qty = to_number(row["quantity"])
    if qty is None or qty <= 0 or qty != int(qty):
        reasons.append("invalid_quantity")
    cost = to_number(row["unit_cost"])
    if cost is None or cost < 0:
        reasons.append("invalid_unit_cost")
    if str(row["returned"]).strip() not in {"0", "1"}:
        reasons.append("invalid_returned_flag")
    if is_missing(row["order_id"]):
        reasons.append("missing_order_id")
    return reasons


def number_text(value):
    """Format a number without a trailing .0 for whole values."""
    return str(int(value)) if float(value).is_integer() else f"{value:.2f}"


def read_input(path):
    path = Path(path)
    if not path.exists():
        raise InputError(f"Input file not found: {path}")
    if path.stat().st_size == 0:
        raise InputError(f"Input file is empty (0 bytes): {path}")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise InputError(f"Input file is missing required columns: {missing}")
    return df[EXPECTED_COLUMNS]


def clean(input_path, output_dir):
    raw = read_input(input_path)
    raw = raw.copy()
    raw.insert(0, "raw_row", range(1, len(raw) + 1))  # 1 based data row number
    log = []

    def add_log(raw_row, order_id, issue, action, detail):
        log.append({"raw_row": raw_row, "order_id": order_id,
                    "issue_type": issue, "action": action, "detail": detail})

    # Step 1: exact duplicates (all 8 fields identical). Keep the first copy.
    dup_mask = raw.duplicated(subset=EXPECTED_COLUMNS, keep="first")
    first_row_of = {}
    for _, r in raw[~dup_mask].iterrows():
        first_row_of.setdefault(tuple(r[EXPECTED_COLUMNS]), r["raw_row"])
    for _, r in raw[dup_mask].iterrows():
        kept = first_row_of[tuple(r[EXPECTED_COLUMNS])]
        add_log(r["raw_row"], r["order_id"], "exact_duplicate", "removed",
                f"identical to raw_row {kept}; first copy kept")
    duplicates_removed = int(dup_mask.sum())
    deduped = raw[~dup_mask].copy()

    # Step 2: same order_id with different content. Keep both, flag for review.
    id_counts = deduped["order_id"].value_counts()
    for oid in id_counts[id_counts > 1].index:
        if is_missing(oid):
            continue
        rows = deduped[deduped["order_id"] == oid]["raw_row"].tolist()
        for rr in rows:
            add_log(rr, oid, "duplicate_order_id_conflict", "kept_flagged",
                    f"order_id shared by raw_rows {rows} with different content")

    # Step 3: trim text fields and standardise category labels.
    for col in ["order_id", "region", "category"]:
        deduped[col] = deduped[col].astype(str)
    for idx, r in deduped.iterrows():
        new_cat = r["category"].strip().title()
        new_reg = r["region"].strip().title()
        if new_cat != r["category"]:
            add_log(r["raw_row"], r["order_id"], "category_label", "standardised",
                    f"'{r['category']}' changed to '{new_cat}'")
            deduped.at[idx, "category"] = new_cat
        if new_reg != r["region"]:
            add_log(r["raw_row"], r["order_id"], "region_label", "standardised",
                    f"'{r['region']}' changed to '{new_reg}'")
            deduped.at[idx, "region"] = new_reg
        deduped.at[idx, "order_id"] = r["order_id"].strip()

    # Step 4: quarantine rows that break a constraint.
    reasons_by_idx = {idx: check_constraints(r) for idx, r in deduped.iterrows()}
    bad_idx = [i for i, reasons in reasons_by_idx.items() if reasons]
    quarantine = deduped.loc[bad_idx].copy()
    quarantine["quarantine_reason"] = [";".join(reasons_by_idx[i]) for i in bad_idx]
    for _, r in quarantine.iterrows():
        add_log(r["raw_row"], r["order_id"], r["quarantine_reason"], "quarantined",
                f"date='{r['date']}' unit_price='{r['unit_price']}' "
                f"quantity='{r['quantity']}' returned='{r['returned']}'")
    accepted = deduped.drop(index=bad_idx).copy()

    # Step 5: line_revenue = quantity x unit_price for valid non returned rows.
    revenue = []
    for _, r in accepted.iterrows():
        if r["returned"].strip() == "1":
            revenue.append("")
        else:
            revenue.append(number_text(float(r["quantity"]) * float(r["unit_price"])))
    accepted["line_revenue"] = revenue
    accepted["quantity"] = accepted["quantity"].str.strip()
    accepted["unit_price"] = accepted["unit_price"].str.strip()
    accepted["date"] = accepted["date"].str.strip()

    # Step 6: reconcile every input row.
    n_in, n_dup, n_q, n_ok = len(raw), duplicates_removed, len(quarantine), len(accepted)
    reconciled = (n_in == n_ok + n_dup + n_q)
    revenue_rows = int((accepted["line_revenue"] != "").sum())
    recon = pd.DataFrame([
        ("input_rows", n_in),
        ("exact_duplicates_removed", n_dup),
        ("unique_rows_after_dedup", n_in - n_dup),
        ("quarantined_rows", n_q),
        ("quarantined_invalid_date", sum("invalid_date" in x for x in quarantine["quarantine_reason"])),
        ("quarantined_missing_unit_price", sum("missing_unit_price" in x for x in quarantine["quarantine_reason"])),
        ("accepted_rows_in_clean_csv", n_ok),
        ("accepted_rows_returned_no_revenue", n_ok - revenue_rows),
        ("accepted_rows_with_line_revenue", revenue_rows),
        ("total_line_revenue", number_text(sum(float(x) for x in accepted["line_revenue"] if x != ""))),
        ("duplicate_order_id_conflicts", sum(1 for e in log if e["issue_type"] == "duplicate_order_id_conflict")),
        ("reconciles_input_eq_clean_plus_dup_plus_quarantine", reconciled),
    ], columns=["metric", "value"])

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    clean_cols = EXPECTED_COLUMNS + ["line_revenue"]
    accepted[clean_cols].to_csv(out / "retail_sales_clean.csv", index=False, lineterminator="\n")
    quarantine[["raw_row"] + EXPECTED_COLUMNS + ["quarantine_reason"]].to_csv(
        out / "quarantine.csv", index=False, lineterminator="\n")
    log_df = pd.DataFrame(log, columns=["raw_row", "order_id", "issue_type", "action", "detail"])
    log_df = log_df.sort_values(["raw_row", "issue_type"], kind="stable")
    log_df.insert(0, "log_id", [f"Q{i:04d}" for i in range(1, len(log_df) + 1)])
    log_df.to_csv(out / "quality_log.csv", index=False, lineterminator="\n")
    recon.to_csv(out / "reconciliation.csv", index=False, lineterminator="\n")
    return recon, reconciled


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--input", required=True, help="path to the raw CSV")
    parser.add_argument("--output", default="output", help="output folder")
    args = parser.parse_args(argv)
    try:
        recon, reconciled = clean(args.input, args.output)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(recon.to_string(index=False))
    return 0 if reconciled else 1


if __name__ == "__main__":
    sys.exit(main())
