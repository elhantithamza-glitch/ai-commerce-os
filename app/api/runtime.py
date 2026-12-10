"""Production application wiring for PostgreSQL-backed account metadata."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from app.api.app import create_app
from app.approvals.postgres import PostgresApprovalRepository
from app.connectors.bootstrap import build_connector_registry
from app.queue.postgres import PostgresTaskQueue
from app.services.accounts import StoreAccountService
from app.services.postgres_accounts import PostgresStoreAccountRepository


def create_runtime_app() -> FastAPI:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL must be configured")
    pool = ConnectionPool(conninfo=database_url, min_size=1, max_size=5, open=False)
    service = StoreAccountService(PostgresStoreAccountRepository(pool.connection))
    approvals = PostgresApprovalRepository(pool.connection)
    task_queue = PostgresTaskQueue(pool.connection)
    api = create_app(build_connector_registry(), service, approvals, task_queue)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        pool.open()
        try:
            yield
        finally:
            pool.close()

    api.router.lifespan_context = lifespan
    return api
