"""JSON-lines logging to stderr with a run id, shared by the command-line entry points."""

import json
import logging
import sys
import uuid
from datetime import UTC, datetime

STANDARD_LOG_RECORD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonLogFormatter(logging.Formatter):
    def __init__(self, run_id: str) -> None:
        super().__init__()
        self._run_id = run_id

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "run_id": self._run_id,
        }
        entry |= {
            key: value
            for key, value in vars(record).items()
            if key not in STANDARD_LOG_RECORD_FIELDS
        }
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> str:
    """Sends JSON logs to stderr and returns the run id stamped on every line."""
    run_id = uuid.uuid4().hex[:12]
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter(run_id))
    logging.basicConfig(level=level, handlers=[handler], force=True)
    return run_id
