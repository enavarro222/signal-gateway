"""Tests of the actions, the attachments and the notify entity."""

from __future__ import annotations

import base64
from pathlib import Path

from homeassistant.components.notify import DOMAIN as NOTIFY_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.signal_gateway.attachments import async_load_attachments
from custom_components.signal_gateway.const import DOMAIN

from .conftest import FRIEND, GROUP, NUMBER, URL, make_entry


def sent(api: AiohttpClientMocker, path: str = "/v2/send") -> list[dict[str, object]]:
    """Payloads posted to the API on a path."""
    return [call[2] for call in api.mock_calls if str(call[1]).endswith(path)]


async def send(hass: HomeAssistant, **data: object) -> dict[str, object] | None:
    return await hass.services.async_call(  # type: ignore[return-value]
        DOMAIN, "send_message", data, blocking=True, return_response=True
    )


async def test_send_message(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    # A phone number rendered by a template loses its "+".
    response = await send(
        hass, target=[33600000001, GROUP], message="Hello", title="Alert"
    )
    assert response == {
        "target": "+33600000001",
        "timestamp": 1795037877123,
        "messages": [
            {"target": "+33600000001", "timestamp": 1795037877123},
            {"target": GROUP, "timestamp": 1795037877123},
        ],
    }
    payloads = sent(api)
    assert [p["recipients"] for p in payloads] == [["+33600000001"], [GROUP]]
    assert payloads[0]["message"] == "Alert\nHello"
    assert payloads[0]["number"] == NUMBER
    assert payloads[0]["text_mode"] == "normal"


async def test_send_to_default_recipients(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    await hass.services.async_call(
        DOMAIN, "send_message", {"message": "Hello"}, blocking=True
    )
    assert sent(api)[0]["recipients"] == [FRIEND]


async def test_no_target(hass: HomeAssistant, api: AiohttpClientMocker) -> None:
    entry = make_entry(hass, recipients="")
    assert await hass.config_entries.async_setup(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await send(hass, message="Hello")
    assert err.value.translation_key == "no_target"


async def test_send_failure(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    api.clear_requests()
    api.post(f"{URL}/v2/send", status=400, text="Invalid group")
    with pytest.raises(HomeAssistantError) as err:
        await send(hass, target=GROUP, message="Hello")
    assert err.value.translation_key == "send_failed"
    assert err.value.translation_placeholders["targets"] == GROUP


async def test_styled_text(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    await send(hass, target=FRIEND, message="**Bold**", text_mode="styled")
    assert sent(api)[0]["text_mode"] == "styled"


async def test_attachments(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    api: AiohttpClientMocker,
    tmp_path: Path,
) -> None:
    picture = tmp_path / "picture.jpg"
    picture.write_bytes(b"jpeg")
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    api.get("https://example.com/image.png", content=b"png")
    await send(
        hass,
        target=FRIEND,
        message="Look",
        attachments=[f"file://{picture}"],
        urls=["https://example.com/image.png"],
    )
    assert sent(api)[0]["base64_attachments"] == [
        base64.b64encode(b"jpeg").decode(),
        base64.b64encode(b"png").decode(),
    ]


@pytest.mark.parametrize(
    ("name", "allowed", "key"),
    [
        ("secret.txt", False, "attachment_not_allowed"),
        ("missing.jpg", True, "attachment_not_found"),
        ("big.jpg", True, "attachment_too_large"),
    ],
)
async def test_attachment_refused(
    hass: HomeAssistant, tmp_path: Path, name: str, allowed: bool, key: str
) -> None:
    (tmp_path / "secret.txt").write_text("secret")
    (tmp_path / "big.jpg").write_bytes(b"x" * 11)
    if allowed:
        hass.config.allowlist_external_dirs = {str(tmp_path)}
    with pytest.raises(ServiceValidationError) as err:
        await async_load_attachments(hass, [str(tmp_path / name)], [], max_size=10)
    assert err.value.translation_key == key


@pytest.mark.parametrize(
    ("response", "error", "key"),
    [
        ({"content": b"x" * 11}, ServiceValidationError, "attachment_too_large"),
        (
            {"content": b"x", "headers": {"Content-Length": "11"}},
            ServiceValidationError,
            "attachment_too_large",
        ),
        ({"status": 404}, HomeAssistantError, "attachment_download_failed"),
        ({"exc": TimeoutError()}, HomeAssistantError, "attachment_download_failed"),
    ],
)
async def test_download_refused(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    response: dict[str, object],
    error: type[Exception],
    key: str,
) -> None:
    url = "https://example.com/big.png"
    aioclient_mock.get(url, **response)  # type: ignore[arg-type]
    with pytest.raises(error) as err:
        await async_load_attachments(hass, [], [url], max_size=10)
    assert err.value.translation_key == key  # type: ignore[attr-defined]


async def test_send_reaction(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    api.post(f"{URL}/v1/reactions/{NUMBER}", status=204)
    api.delete(f"{URL}/v1/reactions/{NUMBER}", status=204)
    reaction = {"target": GROUP, "emoji": "✅", "target_timestamp": 1795037877123}
    await hass.services.async_call(DOMAIN, "send_reaction", reaction, blocking=True)
    await hass.services.async_call(
        DOMAIN,
        "send_reaction",
        {**reaction, "target_author": 33698765432, "remove": True},
        blocking=True,
    )
    added, removed = (call for call in api.mock_calls if "reactions" in str(call[1]))
    assert (added[0], removed[0]) == ("POST", "DELETE")
    # By default, the reaction is on our own message.
    assert added[2]["target_author"] == NUMBER
    assert removed[2]["target_author"] == FRIEND


async def test_delete_message(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    api.delete(f"{URL}/v1/remote-delete/{NUMBER}", status=201)
    await hass.services.async_call(
        DOMAIN,
        "delete_message",
        {"target": FRIEND, "target_timestamp": 1795037877123},
        blocking=True,
    )
    assert sent(api, f"/v1/remote-delete/{NUMBER}") == [
        {"recipient": FRIEND, "timestamp": 1795037877123}
    ]


@pytest.mark.parametrize(
    ("action", "path", "data", "key"),
    [
        (
            "send_reaction",
            "reactions",
            {"emoji": "👍", "target_timestamp": 1},
            "reaction_failed",
        ),
        ("delete_message", "remote-delete", {"target_timestamp": 1}, "delete_failed"),
    ],
)
async def test_reaction_and_delete_failures(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    api: AiohttpClientMocker,
    action: str,
    path: str,
    data: dict[str, object],
    key: str,
) -> None:
    api.post(f"{URL}/v1/{path}/{NUMBER}", exc=TimeoutError())
    api.delete(f"{URL}/v1/{path}/{NUMBER}", exc=TimeoutError())
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN, action, {"target": FRIEND, **data}, blocking=True
        )
    assert err.value.translation_key == key


async def test_entry_selection(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    await send(hass, config_entry_id=loaded.entry_id, target=FRIEND, message="Hi")

    with pytest.raises(ServiceValidationError) as err:
        await send(hass, config_entry_id="nope", target=FRIEND, message="Hi")
    assert err.value.translation_key == "entry_not_found"

    other = make_entry(hass, unique_id="other")
    with pytest.raises(ServiceValidationError) as err:
        await send(hass, config_entry_id=other.entry_id, target=FRIEND, message="Hi")
    assert err.value.translation_key == "entry_not_loaded"

    assert await hass.config_entries.async_setup(other.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await send(hass, target=FRIEND, message="Hi")
    assert err.value.translation_key == "choose_entry"


async def test_notify_entity(
    hass: HomeAssistant, loaded: MockConfigEntry, api: AiohttpClientMocker
) -> None:
    await hass.services.async_call(
        NOTIFY_DOMAIN,
        "send_message",
        {"entity_id": "notify.signal", "message": "Hello", "title": "Alert"},
        blocking=True,
    )
    await hass.services.async_call(
        NOTIFY_DOMAIN,
        "send_message",
        {"entity_id": "notify.signal", "message": "Again"},
        blocking=True,
    )
    assert [(p["recipients"], p["message"]) for p in sent(api)] == [
        ([FRIEND], "Alert\nHello"),
        ([FRIEND], "Again"),
    ]
