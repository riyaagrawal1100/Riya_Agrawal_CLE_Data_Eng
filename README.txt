LAB 7: BRONZE-SILVER-GOLD PIPELINE
Beginner-friendly VS Code version

WHAT THIS PROJECT DOES
1. Bronze: stores incoming transaction rows with ingestion time, source file and batch ID.
2. Silver: checks values, converts amount/date, removes duplicate transaction IDs,
   rejects invalid rows and adds customer information.
3. Gold: creates a daily customer summary using validated Silver data only.
4. Quality checks: checks missing IDs and invalid amounts.
5. Incremental / MERGE concept: transaction_id is used as the key. Existing records
   are updated and new records are inserted on later runs.
6. History: table_history.csv records each successful run.
7. Recovery: if Silver validation or quality checks fail, the program stops and does
   not create/update Gold for that run.

HOW TO RUN IN VS CODE
1. Extract this ZIP file.
2. Open the extracted folder in VS Code (File > Open Folder).
3. Install Python 3 if it is not already installed.
4. Open Terminal > New Terminal.
5. Run: python main.py
   If that does not work on Windows, try: py main.py
6. Open the output folder to inspect the generated CSV files.

No pip install, notebook, Databricks account, Spark cluster or extra package is needed.

EXPECTED FIRST RUN WITH THE PROVIDED DATA
- Bronze rows: 6
- Silver valid unique rows: 3
- Rejected rows: 2
- Gold summary rows: 3
- Missing IDs in Silver: 0
- Invalid amounts in Silver: 0

IMPORTANT HONEST SCOPE NOTE
This is a local Python demonstration of the medallion architecture. It demonstrates
Bronze/Silver/Gold, incremental upsert logic and a simple run-history log using CSV
files. It does NOT run Apache Spark or Delta Lake, so the upsert and history are
Delta-style concepts, not actual Delta Lake MERGE or DESCRIBE HISTORY commands.
The original lab lists Databricks, Spark and Delta as its primary tools. If your mentor
expects actual Spark/Delta implementation, ask whether this local Python version is
acceptable before submitting it as a full tool-compliant solution.
