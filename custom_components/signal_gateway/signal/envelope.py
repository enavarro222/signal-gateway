"""Decode signal-cli-rest-api envelopes into Home Assistant event payloads.

The WebSocket stream (`/v1/receive/<number>`, json-rpc mode) delivers one
JSON object per envelope: `{"envelope": {...}, "account": "+33…"}`. This module
turns the interesting ones into flat payloads that automations can use without
digging into the envelope:

- text messages are kept as they are (`signal_received`, unchanged);
- emoji reactions become `signal_gateway_reaction` payloads;
- quoted replies ("Reply" in the Signal apps) become `signal_gateway_reply`
  payloads, on top of their `signal_received` event.

Reactions and replies point to the message they target by its author and its
sent timestamp (ms), the same timestamp `signal_gateway.send_message` returns:
an automation can thus recognise a reaction to one of its own messages.
"""

from __future__ import annotations

import base64
from typing import Any, Optional


def get_data_message(data: dict[str, Any]) -> dict[str, Any]:
    """Return the envelope's dataMessage ({} when there is none)."""
    envelope = data.get("envelope") or {}
    return envelope.get("dataMessage") or {}


def is_text_message(data: dict[str, Any]) -> bool:
    """Whether the envelope carries a text message (the `signal_received` case)."""
    return get_data_message(data).get("message") is not None


def is_reaction(data: dict[str, Any]) -> bool:
    """Whether the envelope carries an emoji reaction."""
    return bool(get_data_message(data).get("reaction"))


def group_recipient(group_id: str) -> str:
    """Turn a group internal id (as in envelopes) into a "group.…" send target.

    signal-cli-rest-api addresses groups as "group." + base64 of the internal
    id, itself a base64 string.

    >>> group_recipient("abcd")
    'group.YWJjZA=='
    """
    return "group." + base64.b64encode(group_id.encode()).decode()


def _is_own(own_number: str, number: Optional[str]) -> bool:
    return bool(own_number) and number == own_number


def _base_payload(data: dict[str, Any], own_number: str) -> dict[str, Any]:
    """Fields shared by reaction and reply payloads."""
    envelope = data.get("envelope") or {}
    data_message = envelope.get("dataMessage") or {}
    source_number = envelope.get("sourceNumber") or envelope.get("source") or ""
    source_uuid = envelope.get("sourceUuid") or ""
    source = source_number or source_uuid
    group_id = (data_message.get("groupInfo") or {}).get("groupId") or ""
    return {
        "account": data.get("account") or own_number,
        "source": source,
        "source_number": source_number,
        "source_uuid": source_uuid,
        "source_name": envelope.get("sourceName") or "",
        "group_id": group_id,
        # Ready-to-use target for send_message / send_reaction: the group, or
        # the sender for a direct message.
        "recipient": group_recipient(group_id) if group_id else source,
        "timestamp": data_message.get("timestamp") or envelope.get("timestamp"),
    }


def parse_reaction(data: dict[str, Any], own_number: str) -> Optional[dict[str, Any]]:
    """Payload of a `signal_gateway_reaction` event, or None if not a reaction."""
    reaction = get_data_message(data).get("reaction")
    if not reaction:
        return None
    target_number = reaction.get("targetAuthorNumber") or ""
    target_uuid = reaction.get("targetAuthorUuid") or ""
    target_author = target_number or reaction.get("targetAuthor") or target_uuid
    return {
        **_base_payload(data, own_number),
        "emoji": reaction.get("emoji") or "",
        "remove": bool(reaction.get("isRemove")),
        "target_author": target_author,
        "target_author_number": target_number,
        "target_author_uuid": target_uuid,
        "target_timestamp": reaction.get("targetSentTimestamp"),
        "target_is_own": _is_own(own_number, target_number or target_author),
    }


def parse_reply(data: dict[str, Any], own_number: str) -> Optional[dict[str, Any]]:
    """Payload of a `signal_gateway_reply` event, or None if not a quoted reply."""
    data_message = get_data_message(data)
    quote = data_message.get("quote")
    if not quote or data_message.get("message") is None:
        return None
    target_number = quote.get("authorNumber") or ""
    target_uuid = quote.get("authorUuid") or ""
    target_author = target_number or quote.get("author") or target_uuid
    return {
        **_base_payload(data, own_number),
        "message": data_message.get("message") or "",
        "target_author": target_author,
        "target_author_number": target_number,
        "target_author_uuid": target_uuid,
        "target_timestamp": quote.get("id"),
        "target_text": quote.get("text") or "",
        "target_is_own": _is_own(own_number, target_number or target_author),
    }
