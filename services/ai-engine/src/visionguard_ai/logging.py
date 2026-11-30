"""Logging setup shared by the CLI and its spawned camera processes."""

import logging


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(processName)s %(name)s %(message)s",
    )
