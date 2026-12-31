"""IMS terms of use require a visible credit wherever their wind is shown."""

import pytest


@pytest.mark.integration
def test_dashboard_credits_ims(client, lamp, login):
    login(lamp[1])
    page = client.get("/dashboard").get_data(as_text=True)
    assert "Israel Meteorological Service (IMS)" in page
