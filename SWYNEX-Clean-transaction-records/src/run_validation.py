"""Run the validation cases and fill validation/validation-results.csv.

Every observed value comes from actually running clean_transactions.py.
A test is marked PASS only when observed matches expected.
All test inputs are small synthetic files created here (labelled synthetic).
"""
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "src" / "clean_transactions.py"
RAW = ROOT / "data" / "raw" / "retail-sales-raw.csv"
VAL = ROOT / "validation"
INPUTS = VAL / "test_inputs"
EVID = VAL / "evidence"
HEADER = "order_id,date,region,category,quantity,unit_price,unit_cost,returned\n"


def run(input_path, out_dir):
    proc = subprocess.run([sys.executable, str(SCRIPT), "--input", str(input_path),
                           "--output", str(out_dir)], capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def read_rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def independent_counts():
    """Count expected results with plain csv logic, separate from the pipeline."""
    rows = read_rows(RAW)
    seen, unique = set(), []
    for r in rows:
        key = tuple(r.values())
        if key not in seen:
            seen.add(key)
            unique.append(r)
    bad_date = sum(1 for r in unique if not (len(r["date"]) == 10 and r["date"][4] == "-"
                                              and r["date"][:4].isdigit()))
    missing_price = sum(1 for r in unique if r["unit_price"].strip() == "")
    both = sum(1 for r in unique if r["unit_price"].strip() == "" and not (
        len(r["date"]) == 10 and r["date"][4] == "-" and r["date"][:4].isdigit()))
    return len(rows), len(rows) - len(unique), bad_date, missing_price, bad_date + missing_price - both


def write_input(name, body):
    INPUTS.mkdir(parents=True, exist_ok=True)
    path = INPUTS / name
    path.write_text(body)
    return path


def save_evidence(name, code, out, err, extra=""):
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / name).write_text(f"exit_code: {code}\n--- stdout ---\n{out}\n--- stderr ---\n{err}\n{extra}")


def main():
    results = []
    tmp = Path(tempfile.mkdtemp())

    # T01 normal input: the supplied practice file
    n, dups, bad_date, missing_price, quarantined = independent_counts()
    out = tmp / "t01"
    code, so, se = run(RAW, out)
    recon = {r["metric"]: r["value"] for r in read_rows(out / "reconciliation.csv")}
    clean_rows = len(read_rows(out / "retail_sales_clean.csv"))
    expected = (f"exit 0; input {n}; duplicates removed {dups}; quarantined {quarantined} "
                f"({bad_date} invalid dates, {missing_price} missing prices); "
                f"clean {n - dups - quarantined}; reconciles True")
    observed = (f"exit {code}; input {recon['input_rows']}; duplicates removed "
                f"{recon['exact_duplicates_removed']}; quarantined {recon['quarantined_rows']} "
                f"({recon['quarantined_invalid_date']} invalid dates, "
                f"{recon['quarantined_missing_unit_price']} missing prices); clean {clean_rows}; "
                f"reconciles {recon['reconciles_input_eq_clean_plus_dup_plus_quarantine']}")
    save_evidence("T01_normal_input.txt", code, so, se)
    results.append(("T01", "Normal input (retail-sales-raw.csv, 525 rows)", expected, observed,
                    "validation/evidence/T01_normal_input.txt; output/reconciliation.csv"))

    # T02 missing input file
    out = tmp / "t02"
    code, so, se = run(tmp / "does-not-exist.csv", out)
    ok_none = not out.exists()
    t02_ok = code == 2 and "Input file not found" in se and ok_none
    expected = "exit 2; error message 'Input file not found'; no output files written"
    observed = f"exit {code}; message '{se.strip().split(': ', 1)[-1][:30]}...'; output folder created: {not ok_none}"
    save_evidence("T02_missing_input.txt", code, so, se)
    results.append(("T02", "Missing input file", expected, observed,
                    "validation/evidence/T02_missing_input.txt"))

    # T03 constraint violation: bad quantity, price, flag, cost (synthetic)
    body = HEADER + (
        "SYN-0001,2026-01-05,North,Office,2,100,60,0\n"      # valid
        "SYN-0002,2026-01-06,East,Home,0,100,60,0\n"          # quantity zero
        "SYN-0003,2026-01-07,West,Home,-3,100,60,0\n"         # negative quantity
        "SYN-0004,2026-01-08,South,Office,2,-50,60,0\n"       # negative price
        "SYN-0005,2026-01-09,South,Office,2,100,60,2\n"       # returned flag 2
        "SYN-0006,2026-02-30,North,Home,1,100,60,0\n"         # impossible date
    )
    path = write_input("synthetic_constraint_violations.csv", body)
    out = tmp / "t03"
    code, so, se = run(path, out)
    q = read_rows(out / "quarantine.csv")
    reasons = {r["order_id"]: r["quarantine_reason"] for r in q}
    clean_ids = [r["order_id"] for r in read_rows(out / "retail_sales_clean.csv")]
    expected = ("clean has only SYN-0001; quarantined: SYN-0002 invalid_quantity, SYN-0003 invalid_quantity, "
                "SYN-0004 invalid_unit_price, SYN-0005 invalid_returned_flag, SYN-0006 invalid_date")
    observed = f"clean ids {clean_ids}; quarantined " + ", ".join(f"{k} {v}" for k, v in reasons.items())
    t03_ok = clean_ids == ["SYN-0001"] and reasons == {
        "SYN-0002": "invalid_quantity", "SYN-0003": "invalid_quantity",
        "SYN-0004": "invalid_unit_price", "SYN-0005": "invalid_returned_flag", "SYN-0006": "invalid_date"}
    save_evidence("T03_constraint_violation.txt", code, so, se, (out / "quarantine.csv").read_text())
    results.append(("T03", "Constraint violation (synthetic rows breaking documented rules)",
                    expected, observed, "validation/evidence/T03_constraint_violation.txt"))

    # T04 zero byte file
    path = write_input("synthetic_empty_file.csv", "")
    out = tmp / "t04"
    code, so, se = run(path, out)
    t04_ok = code == 2 and "Input file is empty" in se and not out.exists()
    expected = "exit 2; error message 'Input file is empty'; no output files written"
    observed = f"exit {code}; message '{se.strip().split(': ', 1)[-1][:25]}...'; output folder created: {out.exists()}"
    save_evidence("T04_empty_file.txt", code, so, se)
    results.append(("T04", "Empty input file (0 bytes)", expected, observed,
                    "validation/evidence/T04_empty_file.txt"))

    # T05 header only file
    path = write_input("synthetic_header_only.csv", HEADER)
    out = tmp / "t05"
    code, so, se = run(path, out)
    recon = {r["metric"]: r["value"] for r in read_rows(out / "reconciliation.csv")}
    expected = "exit 0; input 0; clean 0; quarantined 0; reconciles True"
    observed = (f"exit {code}; input {recon['input_rows']}; clean {len(read_rows(out / 'retail_sales_clean.csv'))}; "
                f"quarantined {recon['quarantined_rows']}; "
                f"reconciles {recon['reconciles_input_eq_clean_plus_dup_plus_quarantine']}")
    save_evidence("T05_header_only.txt", code, so, se)
    results.append(("T05", "Header only file (no data rows)", expected, observed,
                    "validation/evidence/T05_header_only.txt"))

    # T06 duplicates: exact copy removed, same amounts but different order ids kept
    body = HEADER + (
        "SYN-0101,2026-03-01,North,Office,2,100,60,0\n"
        "SYN-0101,2026-03-01,North,Office,2,100,60,0\n"       # exact duplicate
        "SYN-0102,2026-03-01,North,Office,2,100,60,0\n"       # same amounts new id
        "SYN-0103,2026-03-02,East,Home,1,80,50,0\n"
        "SYN-0103,2026-03-02,East,Home,5,80,50,0\n"           # same id different content
    )
    path = write_input("synthetic_duplicates.csv", body)
    out = tmp / "t06"
    code, so, se = run(path, out)
    ids = [r["order_id"] for r in read_rows(out / "retail_sales_clean.csv")]
    log = read_rows(out / "quality_log.csv")
    types = sorted({(r["order_id"], r["issue_type"]) for r in log})
    expected = ("clean ids SYN-0101, SYN-0102, SYN-0103, SYN-0103 (4 rows); exact_duplicate removed "
                "for ['SYN-0101']; duplicate_order_id_conflict flags: 2 for SYN-0103")
    t06_ok = (ids == ["SYN-0101", "SYN-0102", "SYN-0103", "SYN-0103"]
              and ("SYN-0101", "exact_duplicate") in types
              and sum(1 for r in log if r["issue_type"] == "duplicate_order_id_conflict") == 2)
    observed = (f"clean ids {', '.join(ids)} ({len(ids)} rows); "
                f"exact_duplicate removed for {[o for o, t in types if t == 'exact_duplicate']}; "
                f"duplicate_order_id_conflict flags: {sum(1 for r in log if r['issue_type'] == 'duplicate_order_id_conflict')} for SYN-0103")
    save_evidence("T06_duplicates.txt", code, so, se, (out / "quality_log.csv").read_text())
    results.append(("T06", "Duplicate order IDs (exact copy vs same amounts vs conflicting content)",
                    expected, observed, "validation/evidence/T06_duplicates.txt"))

    # T07 category and region cleanup, missing price quarantine
    body = HEADER + (
        "SYN-0201,2026-04-01,north ,home ,2,100,60,0\n"
        "SYN-0202,2026-04-02,East,ELECTRONICS,3,,60,0\n"      # missing price
    )
    path = write_input("synthetic_labels_and_missing_price.csv", body)
    out = tmp / "t07"
    code, so, se = run(path, out)
    cl = read_rows(out / "retail_sales_clean.csv")
    q = read_rows(out / "quarantine.csv")
    t07_ok = (cl[0]["region"] == "North" and cl[0]["category"] == "Home" and cl[0]["line_revenue"] == "200"
              and q[0]["quarantine_reason"] == "missing_unit_price")
    expected = "SYN-0201 cleaned to North/Home with line_revenue 200; SYN-0202 quarantined missing_unit_price"
    observed = (f"{cl[0]['order_id']} cleaned to {cl[0]['region']}/{cl[0]['category']} with line_revenue "
                f"{cl[0]['line_revenue']}; {q[0]['order_id']} quarantined {q[0]['quarantine_reason']}")
    save_evidence("T07_labels_and_missing_price.txt", code, so, se)
    results.append(("T07", "Label trimming and missing unit_price", expected, observed,
                    "validation/evidence/T07_labels_and_missing_price.txt"))

    # PASS or FAIL is set only by comparing observed facts with expected facts
    checks = {
        "T01": results[0][2] == results[0][3],
        "T02": t02_ok,
        "T03": t03_ok,
        "T04": t04_ok,
        "T05": results[4][2] == results[4][3],
        "T06": t06_ok,
        "T07": t07_ok,
    }
    VAL.mkdir(parents=True, exist_ok=True)
    with open(VAL / "validation-results.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"])
        for tid, case, exp, obs, ev in results:
            w.writerow([tid, case, exp, obs, "PASS" if checks[tid] else "FAIL", ev])
    for tid, *_ in results:
        print(tid, "PASS" if checks[tid] else "FAIL")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
