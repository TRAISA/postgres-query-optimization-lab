-- Dimensions. generate.py fills in ${seed} and ${customers}.
-- Every random() call sits in a single-table scan (never above a join), so the row order, and so
-- the data, is the same on every run with the same seed.
SET max_parallel_workers_per_gather = 0;
SELECT setseed(${seed});

INSERT INTO shop.dim_date (date_key, full_date, year, month, month_start)
SELECT TO_CHAR(d, 'YYYYMMDD')::INT, d::DATE, EXTRACT(YEAR FROM d)::INT, EXTRACT(MONTH FROM d)::INT,
       DATE_TRUNC('month', d)::DATE
FROM GENERATE_SERIES(DATE '2025-01-01', DATE '2026-12-31', INTERVAL '1 day') AS d;

INSERT INTO shop.dim_product_category (category_key, category_name)
VALUES (1, 'Furniture'), (2, 'Kitchen'), (3, 'Decor'), (4, 'Bedding'), (5, 'Lighting'), (6, 'Outdoor');

-- 1,200 products, 200 per category, with log-normal prices around each category's median.
INSERT INTO shop.dim_product (product_key, sku, product_name, category_key, list_price, unit_cost)
SELECT p, 'MC-' || LPAD(p::TEXT, 5, '0'),
       (ARRAY['Furniture', 'Kitchen', 'Decor', 'Bedding', 'Lighting', 'Outdoor'])[category_key]
           || ' item ' || p,
       category_key, price, ROUND(price * (0.45 + 0.2 * r_cost)::NUMERIC, 2)
FROM (
    SELECT p, category_key,
           ROUND(GREATEST(4.99, EXP(LN((ARRAY[260, 42, 48, 95, 89, 135])[category_key])
                                    + 0.45 * z))::NUMERIC, 2) AS price,
           r_cost
    FROM (SELECT p, 1 + (p % 6) AS category_key, random_normal() AS z, random() AS r_cost
          FROM GENERATE_SERIES(1, 1200) AS p) AS draws
) AS s;

-- Customers sign up over the whole period, more of them later as the store grows.
-- About 8% are holiday shoppers who sign up between mid-November and December.
INSERT INTO shop.dim_customer (customer_key, province, signup_date, cohort_month)
SELECT c, province, signup, DATE_TRUNC('month', signup)::DATE
FROM (
    SELECT c,
           (ARRAY['ON','ON','ON','ON','ON','ON','QC','QC','QC','BC','BC','AB','AB','MB','SK','NS',
                  'NB','NL','PE','YT'])[1 + FLOOR(r_province * 20)::INT] AS province,
           CASE WHEN r_season < 0.08 THEN
                    CASE WHEN r_year < 0.75 THEN DATE '2025-11-15' + FLOOR(r_day * 47)::INT
                         ELSE DATE '2026-11-15' + FLOOR(r_day * 16)::INT END
                ELSE DATE '2025-01-01' + FLOOR(POWER(r_day, 0.85) * 699)::INT END AS signup
    FROM (SELECT c, random() AS r_province, random() AS r_season, random() AS r_year,
                 random() AS r_day
          FROM GENERATE_SERIES(1, ${customers}) AS c) AS draws
) AS s;
