"""Delete tool caches (used by `make clean`). The data lives in the Docker volume."""

from __future__ import annotations

import shutil

from query_lab.config import PROJECT_ROOT

TARGETS = [PROJECT_ROOT / ".pytest_cache", PROJECT_ROOT / ".ruff_cache"]


def main() -> None:
    for path in TARGETS:
        if path.exists():
            shutil.rmtree(path)
            print(f"removed {path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
