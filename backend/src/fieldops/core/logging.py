"""Structured logging configuration (structlog over the standard library)."""

import logging
import sys
from typing import TextIO

import structlog


def configure_logging(level: str, json_output: bool, stream: TextIO | None = None) -> None:
    """`stream` defaults to stdout; the MCP stdio transport passes stderr (stdout carries
    the protocol)."""
    numeric_level = logging.getLevelNamesMapping()[level.upper()]
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]
    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[*shared_processors, structlog.processors.format_exc_info, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=stream or sys.stdout),
        cache_logger_on_first_use=True,
    )
