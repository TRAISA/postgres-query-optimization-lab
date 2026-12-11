-- Primary keys only. Everything else is a deliberate gap that the cases fix one at a time.
ALTER TABLE shop.dim_date ADD PRIMARY KEY (date_key);
ALTER TABLE shop.dim_product_category ADD PRIMARY KEY (category_key);
ALTER TABLE shop.dim_product ADD PRIMARY KEY (product_key);
ALTER TABLE shop.dim_customer ADD PRIMARY KEY (customer_key);
ALTER TABLE shop.fact_orders ADD PRIMARY KEY (order_id);
ALTER TABLE shop.fact_order_items ADD PRIMARY KEY (order_id, line_no);
ALTER TABLE shop.web_events ADD PRIMARY KEY (event_id);
