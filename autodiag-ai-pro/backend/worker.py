"""Worker RQ pour les analyses longues (utilisé quand REDIS_URL est défini)."""
import os

from redis import Redis
from rq import Queue, Worker

if __name__ == "__main__":
    conn = Redis.from_url(os.environ["REDIS_URL"])
    Worker([Queue("autodiag", connection=conn)], connection=conn).work()
