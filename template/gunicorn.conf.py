import gc
import multiprocessing

import psutil
from django.apps import apps
from django.conf import settings
from django.db import connections
from django.urls import get_resolver

# https://docs.gunicorn.org/en/stable/configure.html#configuration-file

wsgi_app = "config.asgi:application"

# ---- BINDING ----

bind = "0.0.0.0:8000"

# ---- LOGGING ----

loglevel = "info"

accesslog = "-"
access_log_format = '%(t)s %(h)s - "%(r)s" %(s)s %(L)s'

errorlog = "-"

# ---- TIMEOUTS ----

timeout = 30
graceful_timeout = timeout + 10

# ---- WORKERS ----

worker_class = "uvicorn.workers.UvicornWorker"
workers = multiprocessing.cpu_count() + 1

# ---- SHARED MEMORY ----

# Load the app once in the master, so workers share its pages through copy-on-write instead of each importing their own copy.
# https://gunicorn.org/reference/settings/#preload_app
# https://www.rippling.com/blog/rippling-gunicorn-pre-fork-journey-memory-savings-and-cost-reduction
preload_app = True

# Keep the collector off while the app loads: the objects it frees leave holes in pages that workers would later write to.
# post_fork turns it back on in each worker.
# https://docs.python.org/3/library/gc.html#gc.freeze
gc.disable()


def when_ready(server: object) -> None:
    """
    Called once the app is loaded, before any worker is forked.

    https://gunicorn.org/reference/settings/#when_ready
    """
    # Build Django's lazy caches here, otherwise every worker builds its own copy on first use.
    resolver = get_resolver(settings.ROOT_URLCONF)
    _, _ = resolver.url_patterns, resolver.reverse_dict
    for model in apps.get_models():
        model._meta.get_fields()

    # A socket inherited through fork would be shared by every worker.
    connections.close_all()

    # A collection writes to every object it visits, which would copy the shared pages into each worker.
    # Frozen objects are skipped.
    # https://github.com/getsentry/sentry/pull/63001
    gc.freeze()


def post_fork(server: object, worker: object) -> None:
    """
    Called in each worker just after it is forked.

    https://gunicorn.org/reference/settings/#post_fork
    """
    gc.enable()


# ---- MEMORY ----

# Get total available memory in MiB
memory = int(psutil.virtual_memory().total * 0.7 // (2**20))

# ---- MAX REQUESTS ----

# Calculate max_requests (prevent memory leaks)
max_requests = max(200, memory * 50 // 1024)

# Set max_requests_jitter to 5% of max_requests
max_requests_jitter = max_requests // 20
