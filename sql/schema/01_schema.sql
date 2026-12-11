-- MapleCart warehouse: the star schema from the e-commerce revenue and retention project, at a
-- much larger scale. Tables are created without secondary indexes, like a freshly loaded
-- warehouse; primary keys are added after the load. Each case's setup.sql adds its own fix.
DROP SCHEMA IF EXISTS shop CASCADE;
CREATE SCHEMA shop;

CREATE TABLE shop.dim_date (
    date_key     INT NOT NULL,
    full_date    DATE NOT NULL,
    year         INT NOT NULL,
    month        INT NOT NULL,
    month_start  DATE NOT NULL
);

CREATE TABLE shop.dim_product_category (
    category_key   INT NOT NULL,
    category_name  TEXT NOT NULL
);

CREATE TABLE shop.dim_product (
    product_key   INT NOT NULL,
    sku           TEXT NOT NULL,
    product_name  TEXT NOT NULL,
    category_key  INT NOT NULL,
    list_price    NUMERIC(10, 2) NOT NULL,
    unit_cost     NUMERIC(10, 2) NOT NULL
);

CREATE TABLE shop.dim_customer (
    customer_key  INT NOT NULL,
    province      CHAR(2) NOT NULL,
    signup_date   DATE NOT NULL,
    cohort_month  DATE NOT NULL
);

CREATE TABLE shop.fact_orders (
    order_id                 BIGINT NOT NULL,
    customer_key             INT NOT NULL,
    order_date               DATE NOT NULL,
    order_ts                 TIMESTAMP NOT NULL,
    status                   TEXT NOT NULL,   -- delivered, shipped (in transit), cancelled
    estimated_delivery_date  DATE NOT NULL,
    delivered_date           DATE,
    is_late                  BOOLEAN,
    total_amount             NUMERIC(12, 2) NOT NULL
);

CREATE TABLE shop.fact_order_items (
    order_id     BIGINT NOT NULL,
    line_no      INT NOT NULL,
    product_key  INT NOT NULL,
    quantity     INT NOT NULL,
    unit_price   NUMERIC(10, 2) NOT NULL,
    line_amount  NUMERIC(12, 2) NOT NULL
);

-- Clickstream from the storefront, appended in time order like a real event log.
CREATE TABLE shop.web_events (
    event_id      BIGINT NOT NULL,
    event_time    TIMESTAMP NOT NULL,
    session_id    BIGINT NOT NULL,
    customer_key  INT,                -- NULL until the visitor logs in
    event_type    TEXT NOT NULL,      -- page_view, product_view, add_to_cart, checkout, purchase
    page          TEXT NOT NULL
);
