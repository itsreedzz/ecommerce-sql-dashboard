from pathlib import Path
import sqlite3
import sys
import time

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "processed" / "ecommerce.db"


def split_statements(sql_text: str) -> list[tuple[str, str]]:
    statements: list[tuple[str, str]] = []
    for raw in sql_text.split(";"):
        lines = [line for line in raw.splitlines() if line.strip()]
        if not any(not line.lstrip().startswith("--") for line in lines):
            continue
        title = next(
            (line.lstrip("- ").strip() for line in lines if line.lstrip().startswith("--")),
            "SQL Query",
        )
        statements.append((title, raw.strip()))
    return statements


def main() -> None:
    if len(sys.argv) < 2:
        print("Pemakaian: python scripts/run_sql.py <path-ke-file-sql>")
        sys.exit(1)

    sql_path = Path(sys.argv[1])
    if not sql_path.exists():
        print(f"File tidak ditemukan: {sql_path}")
        sys.exit(1)

    statements = split_statements(sql_path.read_text(encoding="utf-8"))
    conn = sqlite3.connect(DB_PATH)
    try:
        for i, (title, query) in enumerate(statements, 1):
            print(f"\n=== [{i}/{len(statements)}] {title} ===", flush=True)
            t0 = time.perf_counter()
            df = pd.read_sql_query(query, conn)
            elapsed = time.perf_counter() - t0
            print(f"(Selesai dalam {elapsed:.2f} detik | {len(df)} baris)", flush=True)
            print(df.to_string(index=False), flush=True)
    finally:
        conn.close()


if __name__ == "__main__":
    main()