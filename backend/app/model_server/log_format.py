"""Structured logs for the model server: the API's privacy boundary plus counts.

``StructuredFormatter`` never serializes messages or free-form extras, which
keeps query and passage text out of the logs by construction. The model server
adds exactly two integer fields to its allow-list, so a request line can say
how much work it carried without saying what the work was.
"""

from __future__ import annotations

import json
import logging

from app.core.logging import StructuredFormatter, configure_logging

#: Integer-only fields a model-server log line may carry, besides the shared ones.
COUNT_FIELDS: tuple[str, ...] = ("text_count", "character_count")


class ModelServerLogFormatter(StructuredFormatter):
    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        counts: dict[str, int] = {}
        for key in COUNT_FIELDS:
            value = getattr(record, key, None)
            if isinstance(value, int) and not isinstance(value, bool):
                counts[key] = value
        if not counts:
            return line
        payload = json.loads(line)
        payload.update(counts)
        return json.dumps(payload, ensure_ascii=True)


def configure_model_server_logging(log_level: str) -> None:
    """The API's logging setup, with the model server's formatter on its handlers."""

    configure_logging(log_level)
    for logger in (
        logging.getLogger(),
        logging.getLogger("uvicorn"),
        logging.getLogger("uvicorn.error"),
        logging.getLogger("uvicorn.access"),
    ):
        for handler in logger.handlers:
            formatter = handler.formatter
            if isinstance(formatter, StructuredFormatter) and not isinstance(
                formatter, ModelServerLogFormatter
            ):
                handler.setFormatter(ModelServerLogFormatter())
