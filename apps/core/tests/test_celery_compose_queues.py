"""Compose workers must consume every Celery queue that tasks are routed to."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[3]
COMPOSE_FILES = ("docker-compose.yml", "docker-compose.prod.yml")
_QUEUE_FLAG = re.compile(r"(?:^|\s)-Q\s+(\S+)")


def _required_queues() -> set[str]:
    queues = {"default"}
    for route in settings.CELERY_TASK_ROUTES.values():
        queue = route.get("queue") if isinstance(route, dict) else None
        if queue:
            queues.add(queue)
    for entry in settings.CELERY_BEAT_SCHEDULE.values():
        queue = (entry.get("options") or {}).get("queue")
        if queue:
            queues.add(queue)
    return queues


def _command_text(command: object) -> str:
    if command is None:
        return ""
    if isinstance(command, list):
        return " ".join(str(part) for part in command)
    return str(command)


def _consumed_queues(compose_path: Path) -> set[str]:
    data = yaml.safe_load(compose_path.read_text())
    consumed: set[str] = set()
    for service in (data.get("services") or {}).values():
        command = _command_text(service.get("command"))
        if "worker" not in command:
            continue
        match = _QUEUE_FLAG.search(command)
        if not match:
            # A worker with no -Q consumes the default queue only.
            consumed.add("default")
            continue
        consumed.update(q.strip() for q in match.group(1).split(",") if q.strip())
    return consumed


class CeleryComposeQueueCoverageTests(SimpleTestCase):
    def test_dev_and_prod_compose_workers_consume_every_routed_queue(self):
        required = _required_queues()
        self.assertTrue(required, "Expected at least the default Celery queue.")
        for filename in COMPOSE_FILES:
            with self.subTest(compose=filename):
                consumed = _consumed_queues(ROOT / filename)
                missing = sorted(required - consumed)
                self.assertFalse(
                    missing,
                    f"{filename} workers do not consume routed queue(s): {missing}. "
                    f"Consumed: {sorted(consumed)}; required: {sorted(required)}.",
                )
