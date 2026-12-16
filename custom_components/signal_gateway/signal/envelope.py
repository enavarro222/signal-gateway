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
import re
from typing import Any, Optional, Union

# The account's own identities: its phone number, plus its UUID once learnt.
# A plain string (the number) is accepted where a set is expected.
OwnIds = Union[str, set[str]]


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


def is_reply(data: dict[str, Any]) -> bool:
    """Whether the envelope is a quoted reply (text or not: a photo, a sticker)."""
    return bool(get_data_message(data).get("quote"))


def group_recipient(group_id: str) -> str:
    """Turn a group internal id (as in envelopes) into a "group.…" send target.

    signal-cli-rest-api addresses groups as "group." + base64 of the internal
    id, itself a base64 string.

    >>> group_recipient("abcd")
    'group.YWJjZA=='
    """
    return "group." + base64.b64encode(group_id.encode()).decode()


_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I
)


def _is_uuid(value: Optional[str]) -> bool:
    return bool(value) and bool(_UUID_RE.match(value or ""))


def _digits(number: Optional[str]) -> str:
    """Phone number reduced to its digits ("+33 6 12…" and "336 12…" match)."""
    return re.sub(r"\D", "", number or "")


def _first_number(own: OwnIds) -> str:
    if isinstance(own, str):
        return own
    return next((i for i in sorted(own) if _digits(i) and not _is_uuid(i)), "")


def _target_is_own(data: dict[str, Any], own: OwnIds, number: str, uuid: str) -> bool:
    """Whether the targeted message was sent by this integration's account.

    The account is recognised by its configured number and by the envelope's
    `account` field, whatever their formatting, or by its UUID. When `own`
    is a set, the account's UUID is learnt the first time a target carries
    both the account's number and a UUID, for envelopes that only give the
    UUID later on.
    """
    own_ids = {own} if isinstance(own, str) else own
    if _is_uuid(number):  # some envelopes give the author only by UUID
        number, uuid = "", uuid or number
    own_numbers = {
        _digits(i) for i in (*own_ids, data.get("account")) if i and not _is_uuid(i)
    }
    own_numbers.discard("")
    if number and _digits(number) in own_numbers:
        if uuid and not isinstance(own, str):
            own.add(uuid)
        return True
    return bool(uuid) and uuid in own_ids


def _base_payload(data: dict[str, Any], own: OwnIds) -> dict[str, Any]:
    """Fields shared by reaction and reply payloads."""
    envelope = data.get("envelope") or {}
    data_message = envelope.get("dataMessage") or {}
    source_number = envelope.get("sourceNumber") or envelope.get("source") or ""
    source_uuid = envelope.get("sourceUuid") or ""
    source = source_number or source_uuid
    group_id = (data_message.get("groupInfo") or {}).get("groupId") or ""
    return {
        "account": data.get("account") or _first_number(own),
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


def parse_reaction(data: dict[str, Any], own: OwnIds) -> Optional[dict[str, Any]]:
    """Payload of a `signal_gateway_reaction` event, or None if not a reaction."""
    reaction = get_data_message(data).get("reaction")
    if not reaction:
        return None
    target_number = reaction.get("targetAuthorNumber") or ""
    target_uuid = reaction.get("targetAuthorUuid") or ""
    target_author = target_number or reaction.get("targetAuthor") or target_uuid
    return {
        **_base_payload(data, own),
        "emoji": reaction.get("emoji") or "",
        "remove": bool(reaction.get("isRemove")),
        "target_author": target_author,
        "target_author_number": target_number,
        "target_author_uuid": target_uuid,
        "target_timestamp": reaction.get("targetSentTimestamp"),
        "target_is_own": _target_is_own(
            data, own, target_number or reaction.get("targetAuthor") or "", target_uuid
        ),
    }


def parse_reply(data: dict[str, Any], own: OwnIds) -> Optional[dict[str, Any]]:
    """Payload of a `signal_gateway_reply` event, or None if not a quoted reply."""
    data_message = get_data_message(data)
    quote = data_message.get("quote")
    if not quote:
        return None
    target_number = quote.get("authorNumber") or ""
    target_uuid = quote.get("authorUuid") or ""
    target_author = target_number or quote.get("author") or target_uuid
    return {
        **_base_payload(data, own),
        # Empty for a reply without text (a photo, a sticker…).
        "message": data_message.get("message") or "",
        "attachments": len(data_message.get("attachments") or []),
        "target_author": target_author,
        "target_author_number": target_number,
        "target_author_uuid": target_uuid,
        "target_timestamp": quote.get("id"),
        "target_text": quote.get("text") or "",
        "target_is_own": _target_is_own(
            data, own, target_number or quote.get("author") or "", target_uuid
        ),
    }
