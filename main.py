import csv
import os
from datetime import datetime
from collections import defaultdict
from uuid import uuid4

# File locations
BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
OUTPUT = os.path.join(BASE, "output")
BRONZE = os.path.join(OUTPUT, "bronze_transactions.csv")
SILVER = os.path.join(OUTPUT, "silver_transactions.csv")
REJECTED = os.path.join(OUTPUT, "rejected_transactions.csv")
GOLD = os.path.join(OUTPUT, "gold_daily_summary.csv")
HISTORY = os.path.join(OUTPUT, "table_history.csv")


def read_csv(path):
    with open(path, "r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows, fields):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def append_csv(path, rows, fields):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    file_exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)


def run_pipeline():
    batch_id = str(uuid4())[:8]
    run_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    customers = read_csv(os.path.join(DATA, "customers.csv"))
    transactions = read_csv(os.path.join(DATA, "transactions.csv"))

    # BRONZE: keep original values and add ingestion details.
    bronze_rows = []
    for row in transactions:
        bronze_rows.append({**row, "ingestion_timestamp": run_time,
                            "source_file": "transactions.csv", "batch_id": batch_id})
    bronze_fields = list(transactions[0].keys()) + [
        "ingestion_timestamp", "source_file", "batch_id"]
    append_csv(BRONZE, bronze_rows, bronze_fields)
    print(f"Bronze complete: {len(bronze_rows)} rows received.")

    # SILVER: validate, remove duplicate IDs and add customer details.
    customer_lookup = {row["customer_id"]: row for row in customers}
    valid_rows, rejected_rows, seen_ids = [], [], set()

    for row in bronze_rows:
        try:
            amount = float(row["amount"])
            tx_time = datetime.strptime(row["transaction_ts"], "%Y-%m-%d %H:%M:%S")
            if amount <= 0 or not row["transaction_id"] or not row["customer_id"]:
                raise ValueError("Missing ID or non-positive amount")
            if row["customer_id"] not in customer_lookup:
                raise ValueError("Customer not found")
            if row["transaction_id"] in seen_ids:
                continue
            seen_ids.add(row["transaction_id"])
            customer = customer_lookup[row["customer_id"]]
            valid_rows.append({
                "transaction_id": row["transaction_id"],
                "customer_id": row["customer_id"],
                "customer_name": customer["customer_name"],
                "city": customer["city"],
                "amount": f"{amount:.2f}",
                "transaction_timestamp": tx_time.strftime("%Y-%m-%d %H:%M:%S"),
                "location": row["location"]
            })
        except (ValueError, TypeError) as error:
            rejected_rows.append({**row, "reason": str(error)})

    rejected_fields = bronze_fields + ["reason"]
    append_csv(REJECTED, rejected_rows, rejected_fields)

    # MERGE / UPSERT concept: transaction_id is the unique key.
    # Existing IDs are updated; new IDs are inserted.
    existing = read_csv(SILVER) if os.path.exists(SILVER) else []
    silver_by_id = {row["transaction_id"]: row for row in existing}
    for row in valid_rows:
        silver_by_id[row["transaction_id"]] = row
    silver_rows = list(silver_by_id.values())
    silver_fields = ["transaction_id", "customer_id", "customer_name", "city",
                     "amount", "transaction_timestamp", "location"]
    write_csv(SILVER, silver_rows, silver_fields)
    print(f"Silver complete: {len(valid_rows)} valid in this batch; "
          f"{len(rejected_rows)} rejected.")

    # Quality checks: stop before Gold if Silver is not valid.
    missing_ids = sum(not r["transaction_id"] or not r["customer_id"] for r in silver_rows)
    invalid_amounts = sum(float(r["amount"]) <= 0 for r in silver_rows)
    if missing_ids or invalid_amounts:
        raise ValueError("Silver quality check failed. Gold was not created.")

    # GOLD: aggregate only validated Silver rows.
    groups = defaultdict(list)
    for row in silver_rows:
        date = row["transaction_timestamp"][:10]
        key = (date, row["customer_id"], row["customer_name"], row["city"])
        groups[key].append(float(row["amount"]))

    gold_rows = []
    for (date, customer_id, name, city), amounts in sorted(groups.items()):
        gold_rows.append({
            "transaction_date": date, "customer_id": customer_id,
            "customer_name": name, "city": city,
            "transaction_count": len(amounts),
            "total_amount": f"{sum(amounts):.2f}",
            "average_amount": f"{sum(amounts) / len(amounts):.2f}"
        })
    gold_fields = ["transaction_date", "customer_id", "customer_name", "city",
                   "transaction_count", "total_amount", "average_amount"]
    write_csv(GOLD, gold_rows, gold_fields)

    # A small history log demonstrates tracking each successful pipeline run.
    history_fields = ["run_time", "batch_id", "bronze_rows", "silver_rows", "rejected_rows", "gold_rows"]
    append_csv(HISTORY, [{"run_time": run_time, "batch_id": batch_id,
                          "bronze_rows": len(bronze_rows), "silver_rows": len(silver_rows),
                          "rejected_rows": len(rejected_rows), "gold_rows": len(gold_rows)}], history_fields)

    print("\nDATA QUALITY RESULTS")
    print("Bronze rows in this batch:", len(bronze_rows))
    print("Silver valid unique rows:", len(silver_rows))
    print("Rejected rows in this batch:", len(rejected_rows))
    print("Gold summary rows:", len(gold_rows))
    print("Missing IDs in Silver:", missing_ids)
    print("Invalid amounts in Silver:", invalid_amounts)
    print("\nSUCCESS: Pipeline completed. Check the output folder.")


if __name__ == "__main__":
    try:
        run_pipeline()
    except Exception as error:
        print("\nPIPELINE STOPPED:", error)
        print("Gold was not processed. Fix the Silver issue and run again.")
