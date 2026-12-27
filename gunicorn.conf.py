"""
Gunicorn configuration for civicos production deployment.

Worker tuning:
- GUNICORN_WORKERS env var sets the worker count (default 6). WEB_CONCURRENCY is still honoured as a fallback. The old default of cpu_count() * 2 + 1 spawned 33 workers (~4 GB) on the 16-CPU shared production host.
- gthread worker handles I/O-bound work (S3, SMTP, GC Notify API)
- threads=2 provides concurrency without asyncio overhead
- timeout=120s accommodates file uploads and slow external APIs
"""

import os

# ---- Binding ----
bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")

# ---- Workers ----
DEFAULT_WORKERS = 6
workers = int(
    os.environ.get("GUNICORN_WORKERS")
    or os.environ.get("WEB_CONCURRENCY")
    or DEFAULT_WORKERS
)
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "2"))

# ---- Timeouts ----
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "120"))
graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.environ.get("GUNICORN_KEEPALIVE", "5"))

# ---- Logging ----
accesslog = "-"  # stdout — collected by container runtime
errorlog = "-"  # stderr
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
access_log_format = (
    '{"remote_addr":"%(h)s","method":"%(m)s","path":"%(U)s",'
    '"status":%(s)s,"response_bytes":%(b)s,"duration_us":%(D)s}'
)

# ---- Worker lifecycle ----
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = int(os.environ.get("GUNICORN_MAX_REQUESTS_JITTER", "100"))

# ---- Trusted proxies (nginx) ----
forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "*")
proxy_protocol = False
