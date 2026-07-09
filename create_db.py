"""Creates all tables for the web app's database (default: data/churn.db).
Safe to re-run - create_all() only adds tables that don't exist yet.
"""
import os

from db.models import Base
from db.session import get_engine


def main():
    os.makedirs("data", exist_ok=True)
    engine = get_engine()
    Base.metadata.create_all(engine)

    print(f"Database ready at {engine.url}")
    print()
    for table_name, table in Base.metadata.tables.items():
        print(f"{table_name}")
        for column in table.columns:
            marker = " PK" if column.primary_key else ""
            print(f"  - {column.name}: {column.type}{marker}")


if __name__ == "__main__":
    main()
