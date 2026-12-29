"""Log JSON su stderr: mai corpi HTTP, intestazioni o valori di configurazione."""
import json
import logging
from datetime import datetime, timezone

SAFE_FIELDS = frozenset({"method", "path", "status", "duration_ms", "host", "port", "demo", "model", "seconds", "tokens"})


class EventFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="seconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            event.update({key: value for key, value in fields.items() if key in SAFE_FIELDS})
        if record.exc_info and record.exc_info[0]:
            event["exception"] = record.exc_info[0].__name__
        return json.dumps(event, ensure_ascii=False)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(EventFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
