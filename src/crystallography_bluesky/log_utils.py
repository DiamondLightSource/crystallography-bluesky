from logging import Logger
from typing import Any, Literal

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def notify(  # once DII toolbox exists, this should be replaced by the toolbox function
    message: str,
    logger: Logger,
    level: LogLevel = "INFO",
    **kwargs: Any,
):
    """Format a log message such that it gets picked up by graylog notifications and
    sent to slack. For example, when the instrument is set to "i15-1",
    logs from this function will be picked up by this
    event definition: https://graylog.diamond.ac.uk/alerts/definitions/6adb2e7cc6cc415af7f2c9fb
    and sent to slack by this notification:
    https://graylog.diamond.ac.uk/alerts/notifications/6abbfaefc6cc415af78f167a

    Args:
        message (str): The message to be logged
        level (LogLevel, optional): The severity level of the log. Defaults to "INFO".
        logger (Logger, optional): The logger to make the log.
    """
    kwargs["extra"] = {
        **kwargs.get("extra", {}),
        "event_type": "notification",
    }

    getattr(logger, level.lower())(message, **kwargs)
