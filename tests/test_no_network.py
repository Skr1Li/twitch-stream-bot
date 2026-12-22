"""Запобіжник із conftest.py справді не пускає тести в мережу."""

import httpx
import pytest


async def test_http_request_is_refused():
    async with httpx.AsyncClient() as client:
        with pytest.raises(RuntimeError, match="вийти в мережу"):
            await client.get("https://example.com")
