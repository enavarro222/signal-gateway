"""Attachments: local files and URLs, encoded in base64 for the API."""

from __future__ import annotations

import base64
from pathlib import Path

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, MAX_ATTACHMENT_SIZE

DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=30)


def _invalid(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _read_file(hass: HomeAssistant, name: str, max_size: int) -> str:
    """Check a local file and return it in base64 (run in the executor)."""
    path = Path(name.removeprefix("file://"))
    if not hass.config.is_allowed_path(str(path)):
        raise _invalid("attachment_not_allowed", path=str(path))
    if not path.is_file():
        raise _invalid("attachment_not_found", path=str(path))
    if (size := path.stat().st_size) > max_size:
        raise _invalid(
            "attachment_too_large", path=str(path), size=str(size), max=str(max_size)
        )
    return base64.b64encode(path.read_bytes()).decode()


async def _download(session: aiohttp.ClientSession, url: str, max_size: int) -> str:
    """Download a URL and return its content in base64."""
    try:
        async with session.get(url, timeout=DOWNLOAD_TIMEOUT) as response:
            response.raise_for_status()
            if int(response.headers.get("Content-Length") or 0) > max_size:
                raise _invalid(
                    "attachment_too_large",
                    path=url,
                    size=response.headers["Content-Length"],
                    max=str(max_size),
                )
            content = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                content.extend(chunk)
                if len(content) > max_size:
                    raise _invalid(
                        "attachment_too_large",
                        path=url,
                        size=str(len(content)),
                        max=str(max_size),
                    )
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="attachment_download_failed",
            translation_placeholders={"url": url, "error": str(err)},
        ) from err
    return base64.b64encode(content).decode()


async def async_load_attachments(
    hass: HomeAssistant,
    paths: list[str],
    urls: list[str],
    verify_ssl: bool = True,
    max_size: int = MAX_ATTACHMENT_SIZE,
) -> list[str]:
    """Return the attachments in base64: local files first, then URLs.

    Local files must be in a directory allowed by ``allowlist_external_dirs``.

    Raises:
        ServiceValidationError: A file is not allowed, missing or too large
        HomeAssistantError: A URL cannot be downloaded

    """
    encoded = [
        await hass.async_add_executor_job(_read_file, hass, path, max_size)
        for path in paths
    ]
    if urls:
        session = async_get_clientsession(hass, verify_ssl=verify_ssl)
        encoded.extend([await _download(session, url, max_size) for url in urls])
    return encoded
