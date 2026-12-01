"""Run a single, read-only SELECT against the configured PropDesk database."""

import argparse
import re
import sys

from . import create_app
from .extensions import db


def run_select(statement):
    """Execute one SELECT statement and return its column names and rows."""
    sql = statement.strip()
    if not re.match(r"(?is)^SELECT\b", sql):
        raise ValueError("Only a single SELECT statement is allowed.")

    app = create_app()
    with app.app_context():
        connection = db.engine.raw_connection()
        try:
            cursor = connection.cursor()
            cursor.execute("PRAGMA query_only = ON")
            cursor.execute(sql)  # sqlite rejects multiple statements here
            if cursor.description is None:
                raise ValueError("Only a single SELECT statement is allowed.")
            return [column[0] for column in cursor.description], cursor.fetchall()
        finally:
            connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("statement", help="one SELECT statement")
    args = parser.parse_args(argv)
    try:
        columns, rows = run_select(args.statement)
    except Exception as exc:
        print(f"Query rejected: {exc}", file=sys.stderr)
        return 1
    print("\t".join(columns))
    for row in rows:
        print("\t".join("" if value is None else str(value) for value in row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
