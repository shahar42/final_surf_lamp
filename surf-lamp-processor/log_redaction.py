"""Keep API keys out of the logs: they travel in weather URLs, and also show up
inside the error messages and tracebacks of the HTTP library."""

import logging
import re

_SECRET_PARAM = re.compile(r'((?:appid|api_?key|token)=)[^&\s"\'\\)]+', re.IGNORECASE)


class RedactingFormatter(logging.Formatter):
    """Masks secret URL parameters in the finished line, traceback included."""

    def format(self, record):
        return _SECRET_PARAM.sub(r'\1***', super().format(record))
