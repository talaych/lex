"""What the stages of both areas share in the state database.

It is the connection pool, the schema migration, the lease that a stage takes on the rows it
claims, and the scope as a SQL condition.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterable
from typing import Any, Self

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from model.identity import LegislationId
from model.registry import REGISTRY
from scraper.config import Scope
from scraper.store.records import ItemRecord, _record
from scraper.store.schema import MIGRATIONS

log = logging.getLogger(__name__)

_MAX_CONNECTIONS = 16
_MIGRATION_LOCK = 7_210_452  # the advisory lock that serialises `migrate`


class StateBase:
    """The connections of the state database, the schema and the lease on claimed rows.

    Args:
        dsn: The Postgres connection string. Connections are pooled, up to 16, so one instance
            is safe to share between threads. A connection is checked each time it is taken.
        lease: How long a claim lasts before another worker may take the item.
    """

    def __init__(self, dsn: str, *, lease: dt.timedelta = dt.timedelta(hours=1)) -> None:
        self._lease = lease
        # A connection can be dropped on the way to the server while it is idle (a network
        # address translation that forgets it, or an outbound address that changes), and the
        # pool learns of it only when a query fails. So each connection is checked when it is
        # taken from the pool, keepalives keep an idle one in use on the network, and one that
        # has been idle for two minutes is closed.
        self._pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=_MAX_CONNECTIONS,
            kwargs={
                "row_factory": dict_row,
                "options": "-c timezone=UTC",
                "keepalives": 1,
                "keepalives_idle": 30,
                "keepalives_interval": 10,
                "keepalives_count": 3,
            },
            check=ConnectionPool.check_connection,
            max_idle=120,
            open=False,
        )
        self._pool.open(wait=True, timeout=30)

    def __enter__(self) -> Self:
        """Returns the state, to be closed on leaving the `with` block."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Closes the connections."""
        self.close()

    def close(self) -> None:
        """Closes the connections."""
        self._pool.close()

    def migrate(self) -> None:
        """Creates the schema, or brings an existing one up to date.

        The migrations are applied in one transaction under an advisory lock, so concurrent
        callers wait for each other and each migration is applied once.
        """
        with self._pool.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version integer NOT NULL)")
            row = conn.execute("SELECT coalesce(max(version), 0) AS version FROM schema_version")
            current = row.fetchone()["version"]
            for version, sql in enumerate(MIGRATIONS[current:], start=current + 1):
                conn.execute(sql)
                conn.execute("INSERT INTO schema_version (version) VALUES (%s)", (version,))
            log.debug("schema at version %d", len(MIGRATIONS))

    def release(self, ids: Iterable[LegislationId], *, explanatory_notes: bool = False) -> None:
        """Releases claimed items. Releasing an item that is not claimed is not an error.

        Args:
            ids: The items.
            explanatory_notes: Whether to release the lease of the explanatory notes stages, which
                is kept apart from the lease of the others.
        """
        paths = [i.path for i in ids]
        lease = "notes_claimed_until" if explanatory_notes else "claimed_until"
        with self._pool.connection() as conn:
            conn.execute(f"UPDATE item SET {lease} = NULL WHERE path = ANY(%s)", (paths,))

    def _claim(
        self,
        condition: str,
        params: list[Any],
        order: str,
        scope: Scope,
        limit: int,
        *,
        explanatory_notes: bool = False,
    ) -> list[ItemRecord]:
        """Leases up to `limit` unleased items in scope that satisfy a condition.

        The rows are chosen and leased by one statement, so concurrent claimers, in threads or
        processes, skip each other's rows. Items with a lease that has run out are available
        again. The placeholders of `condition`, then those of the scope, then the limit and the
        lease are filled in that order.

        Args:
            condition: The SQL condition that makes an item pending for the stage.
            params: The values of the placeholders in `condition`.
            order: The timestamp column to order by after the failure count.
            scope: Only items in scope.
            limit: The most items to claim.
            explanatory_notes: Whether the stage is an explanatory notes stage, which takes the
                notes lease and orders by the notes failure count, so that it neither blocks nor
                is blocked by the other stages.

        Returns:
            The claimed records, in the claim order.
        """
        lease, failures = (
            ("notes_claimed_until", "notes_failures")
            if explanatory_notes
            else ("claimed_until", "failures")
        )
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"WITH picked AS (SELECT path FROM item WHERE {condition} AND {in_scope}"
                f" AND ({lease} IS NULL OR {lease} <= now())"
                f" ORDER BY {failures}, {order}, path LIMIT %s FOR UPDATE SKIP LOCKED),"
                f" claimed AS (UPDATE item SET {lease} = now() + %s FROM picked"
                " WHERE item.path = picked.path RETURNING item.*)"
                f" SELECT * FROM claimed ORDER BY {failures}, {order}, path",
                [*params, *scope_params, limit, self._lease],
            ).fetchall()
        return [_record(row) for row in rows]

    def _count(self, condition: str, params: list[Any], scope: Scope) -> int:
        """Counts the items in scope that satisfy a condition, whether or not they are leased.

        It is the count of what `_claim` would claim with the same `condition` and `params`.

        Args:
            condition: The SQL condition that makes an item pending for the stage.
            params: The values of the placeholders in `condition`.
            scope: Only items in scope.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            row = conn.execute(
                f"SELECT count(*) AS n FROM item WHERE {condition} AND {in_scope}",
                [*params, *scope_params],
            ).fetchone()
        return row["n"]

    def _retire(
        self, id: LegislationId, area: str, digests: Iterable[str | None], served: str
    ) -> list[str]:
        """Keeps the stored files that a stage replaced while an index target may point at them.

        Args:
            id: The item.
            area: The area of the files, `legislation` or `notes`.
            digests: The files; None is skipped.
            served: A SQL query, with the item's path as its one placeholder, that returns a row
                if an index target of the area holds anything of the item.

        Returns:
            The files to delete now, which is all of them if no target holds the item, and none
            otherwise.
        """
        files = sorted({d for d in digests if d})
        if not files:
            return []
        with self._pool.connection() as conn:
            if conn.execute(served, (id.path,)).fetchone() is None:
                return files
            conn.execute(
                "INSERT INTO retired (path, area, digest)"
                " SELECT %s, %s, d FROM unnest(%s::text[]) AS u(d) ON CONFLICT DO NOTHING",
                (id.path, area, files),
            )
        return []

    def _release_retired(
        self, id: LegislationId, area: str, settled: str, params: list[Any], in_use: str
    ) -> list[str]:
        """Drops an item's retired files of an area if no index target can point at them any more.

        Args:
            id: The item.
            area: The area of the files.
            settled: A SQL condition on the item (`i`) that holds once every target of the area
                holds the item as it now is; its placeholders are filled from `params`.
            params: The values of the placeholders in `settled`.
            in_use: A SQL expression on the item (`i`) and the retired file (`r`) that is true if
                the item uses the file again, which is then dropped without being deleted.

        Returns:
            The files to delete.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "DELETE FROM retired r USING item i"
                f" WHERE r.path = %s AND r.area = %s AND i.path = r.path AND {settled}"
                f" RETURNING r.digest, coalesce({in_use}, false) AS in_use",
                [id.path, area, *params],
            ).fetchall()
        return sorted(row["digest"] for row in rows if not row["in_use"])


def _scope_sql(scope: Scope) -> tuple[str, list[Any]]:
    """Expresses a scope as a SQL condition on `item`.

    It is the condition of `Scope.admits`: an `ids` list stands alone; otherwise the type must be
    admitted and the listing year within the limits, where a missing year satisfies no limit.

    Args:
        scope: The scope.

    Returns:
        The condition, and the values of its placeholders.
    """
    if scope.ids is not None:
        return "path = ANY(%s)", [[i.path for i in scope.ids]]
    clauses = ["type = ANY(%s)"]
    params: list[Any] = [[code for code in REGISTRY if scope.admits_type(code)]]
    if scope.first_year is not None:
        clauses.append("listing_year >= %s")
        params.append(scope.first_year)
    if scope.last_year is not None:
        clauses.append("listing_year <= %s")
        params.append(scope.last_year)
    return " AND ".join(clauses), params
