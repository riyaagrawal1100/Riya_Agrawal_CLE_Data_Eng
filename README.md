# Lab 5: Incremental ETL/ELT Pipeline

## 1. Project objective
This project loads customer data into a SQLite target table. It performs an initial full load and then processes only the records supplied in a later batch. New customers are inserted, changed customers are updated, duplicate input is handled, and older updates are rejected.

The pipeline is safe to rerun: the customer ID is the primary key, and a row is updated only when its `updated_at` value is newer than the value already stored.

## 2. Tools used
- Python 3
- SQLite (included with Python)
- CSV files

No third-party Python packages are required.

## 3. Folder structure

```text
lab5_incremental_etl/
│
├── data/
│   ├── initial_customers.csv
│   └── batch2_customers.csv
│
├── output/
│   ├── customers_after_initial.csv
│   ├── customers_after_batch2.csv
│   ├── customers_after_rerun.csv
│   └── audit_log.csv
│
├── main.py
├── etl_pipeline.db
├── README.md
└── run.bat
```

`etl_pipeline.db` is created automatically when the program runs.

## 4. How to run

1. Install Python 3 if it is not already installed.
2. Open this project folder in VS Code.
3. Open the VS Code terminal: **Terminal > New Terminal**.
4. Run:

```bash
python main.py --run-all
```

The program performs these three steps:
1. Initial full load.
2. Second incremental batch.
3. Rerun of the exact same second batch.

On Windows, you can also double-click `run.bat`.

To repeat the demonstration from a completely clean starting point, close the program and delete `etl_pipeline.db` and the files inside `output/`, then run `python main.py --run-all` again. The database is intentionally persistent so separate runs can demonstrate checkpointing and safe reruns.

To run one step separately:

```bash
python main.py --initial
python main.py --batch2
```

The `--batch2` command can be run again to demonstrate idempotency.

## 5. What the sample data tests

| Scenario | Example | Expected action |
|---|---|---|
| Initial full load | C001 to C005 | Insert 5 customers |
| New record | C006 | Insert |
| Changed record | C001 has a newer email and timestamp | Update |
| Duplicate input | C008 appears twice in the same CSV | Keep newest version; count the extra input as rejected |
| Late-arriving record | C007 has an older timestamp but a new customer ID | Insert because the key is not in the target |
| Stale update | C004 has an older timestamp than the target | Reject; do not overwrite newer data |
| Same batch rerun | Run batch 2 again | No duplicate customers; no repeated updates |

Expected counts for the supplied data:

| Run | Source rows | Inserted | Updated | Rejected |
|---|---:|---:|---:|---:|
| Initial load | 5 | 5 | 0 | 0 |
| Second batch | 6 | 3 | 1 | 2 |
| Same batch rerun | 6 | 0 | 0 | 2 |

The target has **8 unique customers** after the second batch and still has 8 after the rerun.

## 6. Incremental logic and watermark

`updated_at` is the watermark column. The checkpoint table stores the highest successfully processed timestamp. After a successful batch, the watermark moves forward but never backwards.

A watermark alone can miss a late-arriving row if its timestamp is older than the current watermark. This project handles the supplied late-arriving example by checking the business key (`customer_id`) as well: a customer ID not yet present in the target is inserted even if its timestamp is old.

For an existing customer, an incoming row is applied only if its timestamp is newer than the stored timestamp. An older version is rejected. This prevents stale data from overwriting newer data.

## 7. Idempotency strategy

Idempotency means that running the same batch more than once does not create duplicate business records or change already-correct records.

This project uses:
- `customer_id` as the primary key in the target table.
- A comparison of incoming and stored `updated_at` values.
- Duplicate removal inside each incoming batch.
- A no-change action when timestamps are equal.
- A checkpoint that moves forward only after successful processing.

## 8. Audit and recovery

Every run is recorded in the `audit_runs` table and exported to `output/audit_log.csv`. It records:
- `run_id`
- batch name
- start and end time
- source row count
- inserted, updated and rejected counts
- success or failure status
- watermark before and after the run

Target changes, audit success record, and checkpoint update are committed in one SQLite transaction. If processing fails before commit, the transaction is rolled back and a FAILED audit entry is written separately. The checkpoint remains at its last successful value, so the batch can be run again safely.

## 9. Output files

- `customers_after_initial.csv`: target after the initial load.
- `customers_after_batch2.csv`: target after the incremental batch.
- `customers_after_rerun.csv`: target after rerunning the same batch.
- `audit_log.csv`: run-by-run counts and status.
- `etl_pipeline.db`: SQLite database containing the target, audit and checkpoint tables.

## 10. Conclusion

The project demonstrates a repeatable incremental ETL pipeline. It performs an initial full load, inserts new records, updates changed records, handles duplicate and late-arriving input, rejects stale updates, records audit information, and safely handles reruns.
