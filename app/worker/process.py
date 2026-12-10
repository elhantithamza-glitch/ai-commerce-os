"""Runnable PostgreSQL worker process with graceful shutdown."""
from __future__ import annotations

import logging
import os
import signal
from datetime import timedelta
from typing import Any

from psycopg_pool import ConnectionPool

from app.queue.postgres import PostgresTaskQueue
from app.queue.store import JobRecord
from app.worker.runtime import HandlerRegistry, TaskHandler, Worker

logger = logging.getLogger(__name__)


def prepare_research(job: JobRecord) -> dict[str, Any]:
    """Validate and acknowledge a research request without performing external research."""
    query = job.payload.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("research query is required")
    return {
        "status": "prepared",
        "query": query.strip(),
        "note": "Request validated; no external research has been performed.",
    }


def build_handlers() -> HandlerRegistry:
    registry = HandlerRegistry()
    registry.register(TaskHandler("research.prepare", prepare_research))
    return registry


def create_worker(
    database_url: str | None = None,
    *,
    lease_seconds: int = 120,
    poll_interval: float = 1.0,
) -> tuple[Worker, ConnectionPool]:
    """Build a worker and its pool; caller owns and must close the pool."""
    url = database_url or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is required to start the worker")
    if lease_seconds < 3:
        raise ValueError("WORKER_LEASE_SECONDS must be at least 3")
    pool = ConnectionPool(conninfo=url, min_size=1, max_size=5, open=False)
    try:
        pool.open(wait=True)
        queue = PostgresTaskQueue(pool.connection)
        worker = Worker(
            queue,
            build_handlers(),
            lease=timedelta(seconds=lease_seconds),
            poll_interval=poll_interval,
        )
        return worker, pool
    except Exception:
        pool.close()
        raise


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    lease_seconds = int(os.environ.get("WORKER_LEASE_SECONDS", "120"))
    poll_interval = float(os.environ.get("WORKER_POLL_INTERVAL", "1"))
    worker, pool = create_worker(
        lease_seconds=lease_seconds,
        poll_interval=poll_interval,
    )

    def request_shutdown(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; stopping worker after current job", signum)
        worker.stop()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    try:
        logger.info("Worker started; polling PostgreSQL task queue")
        worker.run_forever()
    finally:
        pool.close()
        logger.info("Worker stopped; database pool closed")


if __name__ == "__main__":
    main()
