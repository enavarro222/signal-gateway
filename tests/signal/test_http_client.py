import pytest
import aiohttp
from unittest.mock import Mock, AsyncMock
from custom_components.signal_gateway.signal.http_client import SignalHTTPClient


@pytest.mark.asyncio
async def test_http_client_send_message_success():
    # Préparer le mock de session.post pour qu'il soit une coroutine qui retourne un context manager async
    response = AsyncMock()
    response.status = 200
    response.json = AsyncMock(return_value={"result": "ok"})

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = response

    session = AsyncMock()
    session.post = Mock(return_value=mock_cm)

    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )
    result = await client.send_message("+33698765432", "Hello", base64_attachments=None)
    assert result == {"result": "ok"}


@pytest.mark.asyncio
async def test_http_client_send_message_with_styled_mode():
    """Test sending a message with styled text mode."""
    response = AsyncMock()
    response.status = 200
    response.json = AsyncMock(return_value={"result": "ok"})

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = response

    session = AsyncMock()
    session.post = Mock(return_value=mock_cm)

    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )
    result = await client.send_message(
        "+33698765432", "**Bold** and *italic*", text_mode="styled"
    )

    # Verify the payload includes text_mode
    call_args = session.post.call_args
    payload = call_args.kwargs["json"]
    assert payload["text_mode"] == "styled"
    assert payload["message"] == "**Bold** and *italic*"
    assert result == {"result": "ok"}


@pytest.mark.asyncio
async def test_http_client_send_message_with_normal_mode():
    """Test sending a message with normal text mode."""
    response = AsyncMock()
    response.status = 200
    response.json = AsyncMock(return_value={"result": "ok"})

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = response

    session = AsyncMock()
    session.post = Mock(return_value=mock_cm)

    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )
    result = await client.send_message("+33698765432", "Plain text", text_mode="normal")

    # Verify the payload includes text_mode
    call_args = session.post.call_args
    payload = call_args.kwargs["json"]
    assert payload["text_mode"] == "normal"
    assert result == {"result": "ok"}


@pytest.mark.asyncio
async def test_http_client_send_message_default_normal():
    """Test that text_mode defaults to 'normal'."""
    response = AsyncMock()
    response.status = 200
    response.json = AsyncMock(return_value={"result": "ok"})

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = response

    session = AsyncMock()
    session.post = Mock(return_value=mock_cm)

    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )
    # Call without specifying text_mode
    result = await client.send_message("+33698765432", "Test message")

    # Verify the default is "normal"
    call_args = session.post.call_args
    payload = call_args.kwargs["json"]
    assert payload["text_mode"] == "normal"
    assert result == {"result": "ok"}


def _session_with_status(status: int, text: str = ""):
    response = AsyncMock()
    response.status = status
    response.text = AsyncMock(return_value=text)
    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = response
    session = AsyncMock()
    session.post = Mock(return_value=mock_cm)
    session.delete = Mock(return_value=mock_cm)
    return session


@pytest.mark.asyncio
async def test_http_client_send_reaction_posts_payload():
    """A reaction is POSTed to /v1/reactions/<number>."""
    session = _session_with_status(204)
    client = SignalHTTPClient(
        api_url="http://localhost:8080/", phone_number="+33612345678", session=session
    )

    await client.send_reaction("group.abc=", "✅", "+33612345678", 1795037877123)

    session.delete.assert_not_called()
    args, kwargs = session.post.call_args
    assert args[0] == "http://localhost:8080/v1/reactions/+33612345678"
    assert kwargs["json"] == {
        "recipient": "group.abc=",
        "reaction": "✅",
        "target_author": "+33612345678",
        "timestamp": 1795037877123,
    }


@pytest.mark.asyncio
async def test_http_client_send_reaction_remove_uses_delete():
    """remove=True sends the same payload with DELETE."""
    session = _session_with_status(204)
    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    await client.send_reaction("+33698765432", "👍", "+33698765432", 42, remove=True)

    session.post.assert_not_called()
    assert session.delete.call_args.kwargs["json"]["timestamp"] == 42


@pytest.mark.asyncio
async def test_http_client_send_reaction_api_error():
    """An error status raises RuntimeError with the API text."""
    session = _session_with_status(400, "unknown target")
    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    with pytest.raises(RuntimeError, match="Signal API error: 400 - unknown target"):
        await client.send_reaction("+33698765432", "👍", "+33698765432", 42)


@pytest.mark.asyncio
async def test_http_client_send_reaction_connection_error():
    """Connection errors are propagated."""
    session = AsyncMock()
    session.post = Mock(side_effect=aiohttp.ClientError("down"))
    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    with pytest.raises(aiohttp.ClientError):
        await client.send_reaction("+33698765432", "👍", "+33698765432", 42)


@pytest.mark.asyncio
async def test_http_client_remote_delete_sends_payload():
    """A deletion is a DELETE on /v1/remote-delete/<number>."""
    session = _session_with_status(201)
    client = SignalHTTPClient(
        api_url="http://localhost:8080/", phone_number="+33612345678", session=session
    )

    await client.remote_delete("group.abc=", 1795037877123)

    args, kwargs = session.delete.call_args
    assert args[0] == "http://localhost:8080/v1/remote-delete/+33612345678"
    assert kwargs["json"] == {"recipient": "group.abc=", "timestamp": 1795037877123}


@pytest.mark.asyncio
async def test_http_client_remote_delete_api_error():
    """An error status raises RuntimeError with the API text."""
    session = _session_with_status(400, "message not found")
    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    with pytest.raises(RuntimeError, match="Signal API error: 400 - message not found"):
        await client.remote_delete("+33698765432", 42)


@pytest.mark.asyncio
async def test_http_client_remote_delete_connection_error():
    """Connection errors are propagated."""
    session = AsyncMock()
    session.delete = Mock(side_effect=aiohttp.ClientError("down"))
    client = SignalHTTPClient(
        api_url="http://localhost:8080", phone_number="+33612345678", session=session
    )

    with pytest.raises(aiohttp.ClientError):
        await client.remote_delete("+33698765432", 42)
