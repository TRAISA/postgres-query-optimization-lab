# Benchmark machine and settings

Timings depend on hardware and caching, so compare the before/after ratio rather than
the absolute numbers. Every query runs warm: one dropped warm-up run, then up to
15 timed runs (5 minimum, stopping after 30 s).

- Run date: 2026-12-11
- Host: Windows 11, Intel(R) Core(TM) i7-14650HX, 24 logical CPUs
- PostgreSQL runs in Docker (postgres:16-alpine); docker-compose.yml fixes the settings
- Data: 598,730 orders, 1,567,949 order lines, 4,000,000 web events, 150,000 customers (seed 42, scale 1.0)

| Setting | Value |
|---|---|
| `server_version` | 16.16 |
| `shared_buffers` | 256MB |
| `work_mem` | 16MB |
| `effective_cache_size` | 1GB |
| `random_page_cost` | 1.1 |
| `jit` | off |
| `max_parallel_workers_per_gather` | 2 |
