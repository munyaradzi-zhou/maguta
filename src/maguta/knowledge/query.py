"""Read only Cypher for the ``graph_query`` tool.

Three layers, so no single check has to be perfect:

1. a static check that refuses write and procedure clauses and any label or relationship
   type outside the graph schema (``LABELS``, ``RELATIONSHIPS``);
2. execution inside a READ transaction, which Neo4j itself refuses to write in;
3. a row cap and a server side timeout.
"""

from __future__ import annotations

import re
from typing import Any

from neo4j import Driver, ManagedTransaction, unit_of_work

from maguta.knowledge.graph import LABELS, RELATIONSHIPS

MAX_ROWS = 200
TIMEOUT_S = 10.0

_FORBIDDEN = (
    "CREATE",
    "MERGE",
    "DELETE",
    "DETACH",
    "SET",
    "REMOVE",
    "DROP",
    "LOAD",
    "CALL",
    "FOREACH",
    "USE",
    "GRANT",
    "DENY",
    "REVOKE",
    "ALTER",
    "RENAME",
    "START",
    "STOP",
    "TERMINATE",
    "SHOW",
)
_FORBIDDEN_RE = re.compile(r"\b(" + "|".join(_FORBIDDEN) + r")\b", re.IGNORECASE)
_STRINGS_RE = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
_COMMENTS_RE = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
_BACKTICK_RE = re.compile(r"`")
_NODE_LABELS_RE = re.compile(r"\(\s*\w*\s*((?::\s*[\w|&!%]+\s*)+)")
_REL_TYPES_RE = re.compile(r"\[\s*\w*\s*:\s*([\w|!]+)")
_NAME_RE = re.compile(r"[A-Za-z_]\w*")


class ReadOnlyCypherError(ValueError):
    """The query could write, call procedures, or reach outside the graph schema."""


def check_read_only(cypher: str) -> None:
    """Raise ``ReadOnlyCypherError`` unless ``cypher`` is a plain read over the schema."""
    if _BACKTICK_RE.search(cypher):
        msg = "backtick quoted names are not allowed"
        raise ReadOnlyCypherError(msg)
    code = _STRINGS_RE.sub("''", _COMMENTS_RE.sub(" ", cypher))
    if ";" in code:
        msg = "one statement only"
        raise ReadOnlyCypherError(msg)
    if match := _FORBIDDEN_RE.search(code):
        msg = f"{match.group(1).upper()} is not allowed: graph queries are read only"
        raise ReadOnlyCypherError(msg)
    for group in _NODE_LABELS_RE.findall(code):
        for name in _NAME_RE.findall(group):
            if name not in LABELS:
                msg = f"unknown label {name!r}; labels: {', '.join(sorted(LABELS))}"
                raise ReadOnlyCypherError(msg)
    for group in _REL_TYPES_RE.findall(code):
        for name in _NAME_RE.findall(group):
            if name not in RELATIONSHIPS:
                known = ", ".join(sorted(RELATIONSHIPS))
                msg = f"unknown relationship {name!r}; relationships: {known}"
                raise ReadOnlyCypherError(msg)


def run_read_only(
    driver: Driver,
    cypher: str,
    params: dict[str, Any] | None = None,
    database: str | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Rows of a checked read query, and whether they were cut at ``MAX_ROWS``."""
    check_read_only(cypher)

    @unit_of_work(timeout=TIMEOUT_S)
    def work(tx: ManagedTransaction) -> tuple[list[dict[str, Any]], bool]:
        result = tx.run(cypher, params or {})
        rows: list[dict[str, Any]] = []
        for record in result:
            if len(rows) == MAX_ROWS:
                return rows, True
            rows.append(record.data())
        return rows, False

    with driver.session(database=database) as session:
        return session.execute_read(work)
