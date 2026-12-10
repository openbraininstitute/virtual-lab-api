from http import HTTPStatus

import pytest
from httpx import ASGITransport, AsyncClient

from virtual_labs.api import app
from virtual_labs.infrastructure.settings import settings


@pytest.mark.asyncio
async def test_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "APP_VERSION", "2026.11.04.1")
    monkeypatch.setattr(settings, "COMMIT_SHA", "abc123")

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost:8000"
    ) as client:
        response = await client.get(f"{settings.BASE_PATH}/version")

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {
        "app_name": settings.APP_NAME,
        "app_version": "2026.11.04.1",
        "commit_sha": "abc123",
    }
