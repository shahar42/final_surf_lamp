"""API keys must never reach the log output."""

import logging

from log_redaction import RedactingFormatter

URL = "https://api.openweathermap.org/data/2.5/weather?lat=1&appid=s3cretkey&units=metric"


def record(msg, exc_info=None):
    return logging.LogRecord("t", logging.INFO, "f", 1, msg, None, exc_info)


def test_key_masked_and_rest_of_url_kept():
    out = RedactingFormatter("%(message)s").format(record(f"Fetching: {URL} (method: api)"))
    assert out == f"Fetching: {URL.replace('s3cretkey', '***')} (method: api)"


def test_key_masked_in_traceback():
    try:
        raise ValueError(f"503 for url: {URL}")
    except ValueError as e:
        out = RedactingFormatter("%(message)s").format(record("boom", (type(e), e, e.__traceback__)))
    assert "s3cretkey" not in out and "503 for url" in out


def test_lines_without_keys_are_unchanged():
    line = "Cycle completed in 8.1s. Updated 9 arduinos."
    assert RedactingFormatter("%(message)s").format(record(line)) == line
