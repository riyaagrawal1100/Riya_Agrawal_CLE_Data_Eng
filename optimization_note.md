# Lab 6 – Brief Optimization Note

## 1. What was compared?
The notebook compares two ways of preparing data before a join.

**Less efficient approach**
- Starts from the typed raw orders.
- Joins before filtering to the required city.
- Carries more columns into the join than the result needs.

**Improved approach**
- Starts from the cleaned orders.
- Filters to Jaipur before the join.
- Selects only the columns needed for the analysis.
- Joins the smaller result to only the required event columns.

## 2. Why should the improved approach help?
Filtering early reduces the number of rows that continue through later steps. Selecting fewer columns reduces the amount of data Spark needs to carry and process. This can reduce shuffle and memory work on larger datasets.

## 3. Evidence collected
The notebook prints:
- `explain(mode="formatted")` for both approaches, so the physical plans can be compared.
- The number of result rows from both approaches.
- The number of partitions in the cleaned orders DataFrame.

For this small sample, runtime differences may be too small to measure reliably. The physical plan and the smaller input passed to the join are more useful evidence than a single timing result.

## 4. Broadcast join
The customer dimension is derived from the small sample orders table. The notebook uses `broadcast(customer_dimension)` to tell Spark to broadcast this small table for the join. This can avoid shuffling the larger side when the dimension table is genuinely small enough to fit in worker memory.

## 5. Conclusion
The improved approach follows two simple rules: filter early and keep only required columns. Broadcast joins can help when one side is a suitably small table. The best choice should be checked with the physical plan and real data size; broadcasting a large table can hurt performance.
