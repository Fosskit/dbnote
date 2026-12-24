from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from models import DriverKind, SqlDiagnostic, SqlRiskLevel

_DIALECT_MAP: dict[DriverKind, str] = {
    "sqlite": "sqlite",
    "mariadb": "mysql",
    "mysql": "mysql",
    "postgres": "postgres",
    "sqlserver": "tsql",
    "clickhouse": "clickhouse",
}

_REDIS_DESTRUCTIVE = {"FLUSHALL", "FLUSHDB", "DEL", "UNLINK", "SHUTDOWN", "CONFIG", "RENAME"}
_REDIS_WRITE = {"SET", "MSET", "HSET", "HDEL", "LPUSH", "RPUSH", "LPOP", "RPOP", "SADD", "SREM", "ZADD", "ZREM", "EXPIRE", "INCR", "DECR"}


def _classify_redis_risk(command_text: str) -> SqlRiskLevel:
    highest: SqlRiskLevel = "read"
    for line in command_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("--"):
            continue
        cmd = stripped.split(maxsplit=1)[0].upper()
        if cmd in _REDIS_DESTRUCTIVE:
            return "destructive"
        if cmd in _REDIS_WRITE:
            highest = "write"
    return highest


def classify_sql_risk(sql: str, driver: DriverKind = "sqlite") -> SqlRiskLevel:
    if driver == "redis":
        return _classify_redis_risk(sql)

    dialect = _DIALECT_MAP.get(driver, "sqlite")
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except Exception:
        upper = sql.upper()
        if any(kw in upper for kw in ("DROP ", "TRUNCATE ", "ALTER ")):
            return "destructive"
        if ("DELETE " in upper or "UPDATE " in upper) and "WHERE " not in upper:
            return "destructive"
        if any(kw in upper for kw in ("INSERT ", "UPDATE ", "DELETE ", "CREATE ", "REPLACE ")):
            return "write"
        return "read"

    truncate_cls = getattr(exp, "TruncateTable", None)
    highest: SqlRiskLevel = "read"
    for stmt in statements:
        if stmt is None:
            continue
        if isinstance(stmt, (exp.Drop, exp.Alter)) or (truncate_cls and isinstance(stmt, truncate_cls)):
            return "destructive"
        if isinstance(stmt, exp.Delete) and stmt.args.get("where") is None:
            return "destructive"
        if isinstance(stmt, exp.Update) and stmt.args.get("where") is None:
            return "destructive"
        if isinstance(stmt, (exp.Insert, exp.Update, exp.Delete, exp.Create)):
            highest = "write"
    return highest


def validate_sql_syntax(sql: str, driver: DriverKind = "sqlite") -> list[SqlDiagnostic]:
    if driver == "redis" or not sql.strip():
        return []
    dialect = _DIALECT_MAP.get(driver, "sqlite")
    try:
        sqlglot.parse(sql, read=dialect)
        return []
    except ParseError as exc:
        diagnostics: list[SqlDiagnostic] = []
        for err in exc.errors or []:
            line = max(1, int(err.get("line") or 1))
            col = max(1, int(err.get("col") or 1))
            diagnostics.append(
                SqlDiagnostic(
                    line=line,
                    column=col,
                    end_line=line,
                    end_column=col + 1,
                    message=str(err.get("description") or "SQL syntax error"),
                    severity="error",
                )
            )
        if not diagnostics:
            diagnostics.append(
                SqlDiagnostic(
                    line=1,
                    column=1,
                    end_line=1,
                    end_column=2,
                    message=str(exc),
                    severity="error",
                )
            )
        return diagnostics
    except Exception as exc:
        return [
            SqlDiagnostic(
                line=1,
                column=1,
                end_line=1,
                end_column=2,
                message=str(exc),
                severity="error",
            )
        ]


def format_sql(sql: str, driver: DriverKind = "sqlite") -> str:
    if driver == "redis" or not sql.strip():
        return sql
    dialect = _DIALECT_MAP.get(driver, "sqlite")
    formatted = sqlglot.transpile(sql, read=dialect, write=dialect, pretty=True)
    return ";\n\n".join(stmt.strip() for stmt in formatted if stmt.strip())
