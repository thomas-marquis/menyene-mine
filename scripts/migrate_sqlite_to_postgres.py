"""One-shot migration: copy all data from SQLite into Postgres.

Reads every row from the local SQLite file and inserts into Postgres in
FK-safe order (recipes first, then recipe_drafts and meals, then
grocery_items), preserving primary keys. Afterwards resets PG sequences
and verifies per-table counts match between source and destination.

Usage:
    uv run python scripts/migrate_sqlite_to_postgres.py \
        --sqlite-path ./menyene_mine.db.bckp \
        --postgres-url postgresql+asyncpg://menyene_mine:menyene_mine@localhost:5432/menyene_mine
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

TABLES_IN_FK_ORDER = [
    "recipes",
    "recipe_drafts",
    "meals",
    "grocery_items",
]


def _parse_sqlite_datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _parse_sqlite_date(value: str | None) -> date | None:
    if value is None:
        return None
    return date.fromisoformat(value)


def _parse_sqlite_json(value: str | None) -> str | None:
    if value is None:
        return None
    return json.dumps(json.loads(value))


def _row_to_recipe(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "creation_date": _parse_sqlite_datetime(row["creation_date"]),
        "last_updated": _parse_sqlite_datetime(row["last_updated"]),
        "summary": row["summary"],
        "ingredients": _parse_sqlite_json(row["ingredients"]),
        "instructions": _parse_sqlite_json(row["instructions"]),
        "servings": row["servings"],
        "prep_time": row["prep_time"],
        "cook_time": row["cook_time"],
        "difficulty": row["difficulty"],
    }


def _row_to_recipe_draft(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "user_instruction": row["user_instruction"],
        "generated_content": _parse_sqlite_json(row["generated_content"]),
        "status": row["status"].lower(),
        "created_at": _parse_sqlite_datetime(row["created_at"]),
        "updated_at": _parse_sqlite_datetime(row["updated_at"]),
        "recipe_id": row["recipe_id"],
    }


def _row_to_meal(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "date": _parse_sqlite_date(row["date"]),
        "moment": row["moment"],
        "recipe_id": row["recipe_id"],
        "created_at": _parse_sqlite_datetime(row["created_at"]),
        "updated_at": _parse_sqlite_datetime(row["updated_at"]),
    }


def _row_to_grocery_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "quantity": row["quantity"],
        "is_completed": bool(row["is_completed"]),
        "created_at": _parse_sqlite_datetime(row["created_at"]),
        "updated_at": _parse_sqlite_datetime(row["updated_at"]),
    }


ROW_MAPPERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "recipes": _row_to_recipe,
    "recipe_drafts": _row_to_recipe_draft,
    "meals": _row_to_meal,
    "grocery_items": _row_to_grocery_item,
}

INSERT_COLUMNS = {
    "recipes": [
        "id",
        "title",
        "creation_date",
        "last_updated",
        "summary",
        "ingredients",
        "instructions",
        "servings",
        "prep_time",
        "cook_time",
        "difficulty",
    ],
    "recipe_drafts": ["id", "user_instruction", "generated_content", "status", "created_at", "updated_at", "recipe_id"],
    "meals": ["id", "date", "moment", "recipe_id", "created_at", "updated_at"],
    "grocery_items": ["id", "name", "quantity", "is_completed", "created_at", "updated_at"],
}

JSON_COLUMNS = {
    "recipes": {"ingredients", "instructions"},
    "recipe_drafts": {"generated_content"},
    "meals": set(),
    "grocery_items": set(),
}


async def copy_table(
    sqlite_session: AsyncSession,
    pg_session: AsyncSession,
    table: str,
) -> tuple[int, int]:
    mapper = ROW_MAPPERS[table]
    columns = INSERT_COLUMNS[table]
    json_cols = JSON_COLUMNS[table]
    col_list = ", ".join(columns)
    placeholders = ", ".join(f"CAST(:{c} AS json)" if c in json_cols else f":{c}" for c in columns)

    result = await sqlite_session.execute(text(f"SELECT * FROM {table}"))
    rows = [mapper(dict(row._mapping)) for row in result]

    insert_stmt = text(f"INSERT INTO {table} ({col_list}) VALUES ({placeholders})")
    for row_data in rows:
        await pg_session.execute(insert_stmt, row_data)

    return len(rows), len(rows)


async def reset_sequence(pg_session: AsyncSession, table: str) -> None:
    await pg_session.execute(
        text(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
            f"COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)"
        )
    )


async def count_rows(session: AsyncSession, table: str) -> int:
    result = await session.execute(text(f"SELECT COUNT(*) FROM {table}"))
    return int(result.scalar_one())


async def run(sqlite_path: str, postgres_url: str) -> int:
    sqlite_url = f"sqlite+aiosqlite:///{sqlite_path}"
    sqlite_engine = create_async_engine(sqlite_url)
    sqlite_session_factory = async_sessionmaker(sqlite_engine, expire_on_commit=False)

    pg_engine = create_async_engine(postgres_url)
    pg_session_factory = async_sessionmaker(pg_engine, expire_on_commit=False)

    report: list[dict[str, Any]] = []

    async with sqlite_session_factory() as sqlite_session:
        async with pg_session_factory() as pg_session:
            non_empty = [t for t in TABLES_IN_FK_ORDER if await count_rows(pg_session, t) > 0]
            if non_empty:
                print(
                    f"Target Postgres already contains data in: {', '.join(non_empty)}. "
                    "This is a one-shot script — wipe the target schema first if you want to re-run it.",
                    file=sys.stderr,
                )
                await sqlite_engine.dispose()
                await pg_engine.dispose()
                return 1

            async with pg_session.begin():
                for table in TABLES_IN_FK_ORDER:
                    copied, _ = await copy_table(sqlite_session, pg_session, table)
                    await reset_sequence(pg_session, table)
                    report.append({"table": table, "copied": copied})

            for table in TABLES_IN_FK_ORDER:
                sqlite_count = await count_rows(sqlite_session, table)
                pg_count = await count_rows(pg_session, table)
                match = "OK" if sqlite_count == pg_count else "MISMATCH"
                report.append(
                    {
                        "table": table,
                        "sqlite_count": sqlite_count,
                        "pg_count": pg_count,
                        "status": match,
                    }
                )
                if sqlite_count != pg_count:
                    print(f"MISMATCH on {table}: SQLite={sqlite_count} PG={pg_count}", file=sys.stderr)

    await sqlite_engine.dispose()
    await pg_engine.dispose()

    print("\n=== Migration Report ===")
    for entry in report:
        print(entry)

    all_ok = all(e.get("status") == "OK" for e in report if "status" in e)
    print(f"\nOverall: {'SUCCESS' if all_ok else 'FAILED'}")
    return 0 if all_ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy SQLite data into Postgres")
    parser.add_argument("--sqlite-path", default="./menyene_mine.db.bckp", help="Path to the SQLite database file")
    parser.add_argument(
        "--postgres-url",
        default="postgresql+asyncpg://menyene_mine:menyene_mine@localhost:5432/menyene_mine",
        help="Postgres async connection URL",
    )
    args = parser.parse_args()

    if not Path(args.sqlite_path).exists():
        print(f"SQLite file not found: {args.sqlite_path}", file=sys.stderr)
        sys.exit(1)

    sys.exit(asyncio.run(run(args.sqlite_path, args.postgres_url)))


if __name__ == "__main__":
    main()
