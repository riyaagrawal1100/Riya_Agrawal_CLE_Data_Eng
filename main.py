import argparse
import csv
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
DB_PATH = BASE_DIR / "etl_pipeline.db"

COLUMNS = ["customer_id", "name", "city", "email", "updated_at"]


def now_text():
    """Return the current time in a readable UTC format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect_db():
    """Open the SQLite database and create tables if they do not exist."""
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    connection.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            customer_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            email TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS audit_runs (
            run_id TEXT PRIMARY KEY,
            batch_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            source_rows INTEGER NOT NULL,
            inserted_rows INTEGER NOT NULL,
            updated_rows INTEGER NOT NULL,
            rejected_rows INTEGER NOT NULL,
            status TEXT NOT NULL,
            watermark_before TEXT,
            watermark_after TEXT
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_checkpoint (
            checkpoint_id INTEGER PRIMARY KEY CHECK (checkpoint_id = 1),
            last_successful_watermark TEXT
        )
    """)
    connection.execute("""
        INSERT OR IGNORE INTO pipeline_checkpoint
        (checkpoint_id, last_successful_watermark) VALUES (1, NULL)
    """)
    connection.commit()
    return connection


def read_csv(file_path):
    """Read customer rows from a CSV file."""
    with file_path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not set(COLUMNS).issubset(reader.fieldnames):
            raise ValueError("CSV must contain: " + ", ".join(COLUMNS))
        return list(reader)


def validate_row(row):
    """Check that every required field is present."""
    for column in COLUMNS:
        if not str(row.get(column, "")).strip():
            return False
    # The timestamp format is YYYY-MM-DD HH:MM:SS.
    datetime.strptime(row["updated_at"], "%Y-%m-%d %H:%M:%S")
    return True


def export_customers(connection, filename):
    """Save the current target table as a CSV sample."""
    rows = connection.execute("""
        SELECT customer_id, name, city, email, updated_at
        FROM customers ORDER BY customer_id
    """).fetchall()

    OUTPUT_DIR.mkdir(exist_ok=True)
    with (OUTPUT_DIR / filename).open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows([dict(row) for row in rows])


def export_audit(connection):
    """Export audit history so it can be viewed without opening SQLite."""
    rows = connection.execute("SELECT * FROM audit_runs ORDER BY start_time").fetchall()
    headers = [
        "run_id", "batch_name", "start_time", "end_time", "source_rows",
        "inserted_rows", "updated_rows", "rejected_rows", "status",
        "watermark_before", "watermark_after"
    ]
    with (OUTPUT_DIR / "audit_log.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=headers)
        writer.writeheader()
        writer.writerows([dict(row) for row in rows])


def process_file(file_path, sample_name):
    """Load a CSV batch, merge it into the target, and record an audit entry."""
    connection = connect_db()
    run_id = str(uuid.uuid4())
    start_time = now_text()
    inserted = 0
    updated = 0
    rejected = 0
    source_rows = 0

    checkpoint = connection.execute("""
        SELECT last_successful_watermark
        FROM pipeline_checkpoint WHERE checkpoint_id = 1
    """).fetchone()
    watermark_before = checkpoint["last_successful_watermark"]

    try:
        raw_rows = read_csv(file_path)
        source_rows = len(raw_rows)

        # Validate rows. Invalid rows are counted as rejected.
        valid_rows = []
        for row in raw_rows:
            try:
                if validate_row(row):
                    valid_rows.append(row)
                else:
                    rejected += 1
            except (ValueError, TypeError):
                rejected += 1

        # Remove duplicate customer IDs within this batch.
        # If a customer appears more than once, keep the newest updated_at.
        newest_by_id = {}
        for row in valid_rows:
            customer_id = row["customer_id"]
            if customer_id not in newest_by_id:
                newest_by_id[customer_id] = row
            else:
                rejected += 1
                if row["updated_at"] > newest_by_id[customer_id]["updated_at"]:
                    newest_by_id[customer_id] = row

        # A transaction makes the target changes and checkpoint update atomic.
        # If anything fails before commit, SQLite rolls the changes back.
        with connection:
            for row in newest_by_id.values():
                existing = connection.execute(
                    "SELECT * FROM customers WHERE customer_id = ?",
                    (row["customer_id"],)
                ).fetchone()

                if existing is None:
                    # New keys are accepted even if their timestamp is older
                    # than the watermark. This is how a late-arriving new row
                    # is not missed.
                    connection.execute("""
                        INSERT INTO customers
                        (customer_id, name, city, email, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                    """, tuple(row[column] for column in COLUMNS))
                    inserted += 1

                elif row["updated_at"] > existing["updated_at"]:
                    # Existing customer with a newer timestamp: update it.
                    connection.execute("""
                        UPDATE customers
                        SET name = ?, city = ?, email = ?, updated_at = ?
                        WHERE customer_id = ?
                    """, (
                        row["name"], row["city"], row["email"],
                        row["updated_at"], row["customer_id"]
                    ))
                    updated += 1

                elif row["updated_at"] < existing["updated_at"]:
                    # Older version of an existing customer: reject as stale.
                    rejected += 1
                # Same timestamp: no change is needed, so do nothing.

            # Move the watermark forward only; never move it backwards.
            batch_timestamps = [
                row["updated_at"] for row in valid_rows
            ]
            current_watermark = watermark_before
            if batch_timestamps:
                batch_max = max(batch_timestamps)
                if current_watermark is None or batch_max > current_watermark:
                    current_watermark = batch_max

            connection.execute("""
                UPDATE pipeline_checkpoint
                SET last_successful_watermark = ?
                WHERE checkpoint_id = 1
            """, (current_watermark,))

            end_time = now_text()
            connection.execute("""
                INSERT INTO audit_runs (
                    run_id, batch_name, start_time, end_time, source_rows,
                    inserted_rows, updated_rows, rejected_rows, status,
                    watermark_before, watermark_after
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                run_id, file_path.name, start_time, end_time, source_rows,
                inserted, updated, rejected, "SUCCESS",
                watermark_before, current_watermark
            ))

        print(f"\nBatch: {file_path.name}")
        print(f"Source rows: {source_rows}")
        print(f"Inserted: {inserted} | Updated: {updated} | Rejected: {rejected}")
        print("Status: SUCCESS")
        print(f"Watermark: {watermark_before} -> {current_watermark}")

        export_customers(connection, sample_name)
        export_audit(connection)

    except Exception as error:
        # The failed transaction is rolled back. The checkpoint therefore
        # remains at the last successful value, allowing a safe retry.
        end_time = now_text()
        connection.rollback()
        connection.execute("""
            INSERT INTO audit_runs (
                run_id, batch_name, start_time, end_time, source_rows,
                inserted_rows, updated_rows, rejected_rows, status,
                watermark_before, watermark_after
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            run_id, file_path.name, start_time, end_time, source_rows,
            0, 0, rejected, "FAILED", watermark_before, watermark_before
        ))
        connection.commit()
        export_audit(connection)
        print(f"ERROR: {error}")
        print("Status: FAILED - checkpoint was not advanced.")
        raise
    finally:
        connection.close()


def show_target():
    connection = connect_db()
    rows = connection.execute("""
        SELECT customer_id, name, city, email, updated_at
        FROM customers ORDER BY customer_id
    """).fetchall()
    print("\nCURRENT TARGET TABLE")
    print("-" * 85)
    for row in rows:
        print(
            f'{row["customer_id"]:5} | {row["name"]:15} | '
            f'{row["city"]:10} | {row["email"]:25} | {row["updated_at"]}'
        )
    print(f"Total customers: {len(rows)}")
    connection.close()


def run_all():
    print("========== INITIAL FULL LOAD ==========")
    process_file(DATA_DIR / "initial_customers.csv", "customers_after_initial.csv")

    print("\n========== SECOND INCREMENTAL BATCH ==========")
    process_file(DATA_DIR / "batch2_customers.csv", "customers_after_batch2.csv")

    print("\n========== RERUN SAME BATCH ==========")
    process_file(DATA_DIR / "batch2_customers.csv", "customers_after_rerun.csv")

    show_target()
    print("\nFiles saved in the output folder.")


def main():
    parser = argparse.ArgumentParser(
        description="Beginner-friendly incremental ETL pipeline"
    )
    parser.add_argument(
        "--run-all", action="store_true",
        help="Run initial load, second batch, and safe rerun"
    )
    parser.add_argument(
        "--initial", action="store_true",
        help="Run only the initial full load"
    )
    parser.add_argument(
        "--batch2", action="store_true",
        help="Run only the second batch"
    )
    args = parser.parse_args()

    if args.run_all or not (args.initial or args.batch2):
        run_all()
    elif args.initial:
        process_file(DATA_DIR / "initial_customers.csv", "customers_after_initial.csv")
        show_target()
    elif args.batch2:
        process_file(DATA_DIR / "batch2_customers.csv", "customers_after_batch2.csv")
        show_target()


if __name__ == "__main__":
    main()
