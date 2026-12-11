# Materialized view refresh strategy

Case 01 serves the monthly revenue chart from `shop.mv_monthly_category_revenue`. A materialized
view is a stored snapshot: it does not change when new orders arrive, so it must be refreshed.

## How it is refreshed

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY shop.mv_monthly_category_revenue;
```

`make refresh` runs this statement (`sql/cases/01_monthly_revenue_mv/maintain.sql`) and prints
how long it took. `CONCURRENTLY` builds the new snapshot next to the old one and then applies
only the changed rows, so dashboards keep reading the old numbers instead of waiting. It needs
the unique index on `(month_start, category_name)` that `setup.sql` creates.

A plain `REFRESH MATERIALIZED VIEW` (without `CONCURRENTLY`) is faster, but it locks the view
until it finishes, so every dashboard that loads during the refresh waits.

## How often

The refresh costs about as much as one run of the original slow query (see the "Refresh" row
in [case 01](cases/01_monthly_revenue_mv.md)). So the rule is simple: refresh when the data
changes, not when someone looks.

| Data arrives | Refresh | Staleness a viewer can see |
|---|---|---|
| Nightly batch load | Once, as the last step of the load job | None after the load finishes |
| Continuously (live orders) | Every hour | Up to 1 hour, fine for a monthly trend chart |
| Continuously, and the chart must be live | Don't use a materialized view; use an index or a summary table updated by the load | None |

Show the refresh time on the dashboard ("data as of 14:00") so viewers know how fresh it is.
Record it with a small log table, or read `pg_stat_user_tables.last_analyze` as a rough proxy.

## Example schedules

With the [pg_cron](https://github.com/citusdata/pg_cron) extension, inside PostgreSQL:

```sql
SELECT cron.schedule(
    'refresh-monthly-revenue',
    '5 * * * *',  -- every hour at :05
    'REFRESH MATERIALIZED VIEW CONCURRENTLY shop.mv_monthly_category_revenue'
);
```

With cron on the server that runs the load jobs:

```cron
5 * * * *  cd /opt/query-lab && make refresh >> /var/log/query-lab-refresh.log 2>&1
```

Or as the last step of the nightly load, so the view is never older than the data:

```bash
make load && make refresh
```

## Things to watch

- If two refreshes overlap, the second waits for the first. Keep the schedule interval longer
  than the refresh time.
- `CONCURRENTLY` leaves dead rows behind, like any update. Autovacuum cleans them up.
- If the view's query changes, drop and recreate the view (`teardown.sql`, then `setup.sql`);
  `REFRESH` only reruns the stored query.
