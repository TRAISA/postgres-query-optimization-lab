# Data dictionary

All data is synthetic. `make data` builds it inside PostgreSQL with `generate_series` and a seeded
`random()` (seed 42, scale 1.0), so there are no data files to download and the same seed always
gives the same rows. The schema follows the MapleCart star schema from the
[e-commerce revenue and retention project](https://github.com/TRAISA/ecommerce-revenue-retention-bi),
trimmed to the columns the dashboards use, at a much larger scale. MapleCart is a fictional
Canadian home-goods store; amounts are in CAD.

| Table | Rows at scale 1.0 | Grain |
|---|---:|---|
| `shop.dim_date` | 730 | One row per day, 2025-01-01 to 2026-12-31 |
| `shop.dim_product_category` | 6 | Furniture, Kitchen, Decor, Bedding, Lighting, Outdoor |
| `shop.dim_product` | 1,200 | One row per product (200 per category) |
| `shop.dim_customer` | 150,000 | One row per customer |
| `shop.fact_orders` | about 600,000 | One row per order, 2025-01-01 to 2026-11-30 |
| `shop.fact_order_items` | about 1.57 million | One row per order line (1 to 5 per order) |
| `shop.web_events` | 4,000,000 | One row per storefront event, in time order |

`--scale` multiplies customers, repeat orders and events. CI tests use scale 0.01.

## Columns

**dim_date:** `date_key` (YYYYMMDD), `full_date`, `year`, `month`, `month_start`.

**dim_product_category:** `category_key`, `category_name`.

**dim_product:** `product_key`, `sku`, `product_name`, `category_key`, `list_price`, `unit_cost`.
Prices are log-normal around each category's median (Furniture about $260, Kitchen about $42).

**dim_customer:** `customer_key`, `province`, `signup_date`, `cohort_month` (first day of the
signup month).

**fact_orders:** `order_id`, `customer_key`, `order_date`, `order_ts`, `status` (`delivered`,
`shipped` = in transit, `cancelled`), `estimated_delivery_date`, `delivered_date`, `is_late`,
`total_amount` (sum of the order's lines).

**fact_order_items:** `order_id`, `line_no`, `product_key`, `quantity`, `unit_price`,
`line_amount`.

**web_events:** `event_id`, `event_time`, `session_id` (5 events per session), `customer_key`
(NULL until the visitor logs in), `event_type` (`page_view`, `product_view`, `add_to_cart`,
`checkout`, `purchase`), `page`.

Only primary keys exist after `make data`. The missing indexes are deliberate: each case adds
its own fix, and `make bench` removes it again before measuring the next case.

## Patterns built into the data

| Pattern | How it is generated | Used by |
|---|---|---|
| Growth | More customers sign up later in the period, so recent months hold more orders | all cases |
| Holiday peak | About 8% of customers sign up between mid-November and December | case 01 (monthly trend) |
| Loyal customers | Repeat orders go mostly to low customer keys; customer 1 has about 44 orders | case 02 |
| Retention decay | Repeat orders fall mostly soon after signup, so retention drops month by month | case 03 |
| Popular products | Low product keys sell more often | case 04 |
| Orders in transit | Orders from the last 10 days (about 5%) are `shipped`; the oldest are past their estimated delivery date | case 05 |
| Remote provinces | NL, PE and YT get a 10-day delivery estimate instead of 5 | case 05 |
| Time-ordered events | Events are appended in time order, so `event_id` and `event_time` rise together | case 06 (BRIN) |
| Cancellations | About 3% of orders are cancelled and excluded from revenue | cases 01, 03, 04 |
