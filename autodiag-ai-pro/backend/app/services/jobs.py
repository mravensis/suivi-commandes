"""Tâches longues : RQ/Redis si REDIS_URL est défini, sinon pool de threads local.
La progression réelle est écrite en base (table jobs) et l'état intermédiaire de
l'orchestrateur est sauvegardé (reprise après interruption)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app.config import settings

_pool = ThreadPoolExecutor(max_workers=2)


def enqueue(fn: Callable, *args) -> None:
    if settings.redis_url:
        from redis import Redis
        from rq import Queue
        Queue("autodiag", connection=Redis.from_url(settings.redis_url)).enqueue(fn, *args, job_timeout=3600)
    else:
        _pool.submit(fn, *args)
