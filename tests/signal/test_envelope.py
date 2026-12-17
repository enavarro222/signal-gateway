"""Tests for envelope decoding (reactions and quoted replies)."""

from custom_components.signal_gateway.signal.envelope import (
    group_recipient,
    is_reaction,
    is_reply,
    is_text_message,
    parse_reaction,
    parse_reply,
)

OWN = "+15550000000"
FRIEND = "+15551111111"
GROUP_ID = "ZmFrZWdyb3VwaWRmb3Jkb2N1bWVudGF0aW9uMDAwMDA="


def envelope(data_message, source=FRIEND, account=OWN):
    """Build a json-rpc envelope as signal-cli-rest-api sends it."""
    return {
        "envelope": {
            "source": source,
            "sourceNumber": source,
            "sourceUuid": "uuid-friend",
            "sourceName": "Friend",
            "sourceDevice": 1,
            "timestamp": 1797404500000,
            "dataMessage": {"timestamp": 1797404500000, **data_message},
        },
        "account": account,
    }


def reaction(emoji="👍", target=OWN, is_remove=False, group=None):
    data_message = {
        "message": None,
        "reaction": {
            "emoji": emoji,
            "targetAuthor": target,
            "targetAuthorNumber": target,
            "targetAuthorUuid": "uuid-target",
            "targetSentTimestamp": 1797404400214,
            "isRemove": is_remove,
        },
    }
    if group:
        data_message["groupInfo"] = {"groupId": group, "type": "DELIVER"}
    return envelope(data_message)


def reply(text="c'est fait", target=OWN, group=None):
    data_message = {
        "message": text,
        "quote": {
            "id": 1797404400214,
            "author": target,
            "authorNumber": target,
            "authorUuid": "uuid-target",
            "text": "Médicament à donner",
        },
    }
    if group:
        data_message["groupInfo"] = {"groupId": group, "type": "DELIVER"}
    return envelope(data_message)


def test_group_recipient_matches_signal_cli_rest_api_format():
    assert (
        group_recipient(GROUP_ID)
        == "group.Wm1GclpXZHliM1Z3YVdSbWIzSmtiMk4xYldWdWRHRjBhVzl1TURBd01EQT0="
    )


def test_kinds():
    assert is_reaction(reaction())
    assert not is_text_message(reaction())
    assert is_text_message(reply())
    assert not is_reaction(reply())
    receipt = {"envelope": {"source": FRIEND, "receiptMessage": {"isRead": True}}}
    assert not is_reaction(receipt)
    assert not is_text_message(receipt)


def test_parse_reaction_in_group_on_own_message():
    payload = parse_reaction(reaction(group=GROUP_ID), OWN)
    assert payload == {
        "account": OWN,
        "source": FRIEND,
        "source_number": FRIEND,
        "source_uuid": "uuid-friend",
        "source_name": "Friend",
        "group_id": GROUP_ID,
        "recipient": group_recipient(GROUP_ID),
        "timestamp": 1797404500000,
        "emoji": "👍",
        "remove": False,
        "target_author": OWN,
        "target_author_number": OWN,
        "target_author_uuid": "uuid-target",
        "target_timestamp": 1797404400214,
        "target_is_own": True,
    }


def test_parse_reaction_direct_message_removal_on_other_message():
    payload = parse_reaction(reaction(target=FRIEND, is_remove=True), OWN)
    assert payload["group_id"] == ""
    assert payload["recipient"] == FRIEND
    assert payload["remove"] is True
    assert payload["target_is_own"] is False


def test_parse_reaction_without_numbers_falls_back_to_uuid():
    data = reaction()
    react = data["envelope"]["dataMessage"]["reaction"]
    react["targetAuthor"] = react["targetAuthorNumber"] = None
    data["envelope"]["source"] = data["envelope"]["sourceNumber"] = None
    payload = parse_reaction(data, OWN)
    assert payload["source"] == "uuid-friend"
    assert payload["recipient"] == "uuid-friend"
    assert payload["target_author"] == "uuid-target"
    assert payload["target_is_own"] is False


def test_parse_reaction_ignores_other_envelopes():
    assert parse_reaction(reply(), OWN) is None
    assert parse_reaction({"envelope": {"typingMessage": {}}}, OWN) is None
    assert parse_reaction({}, OWN) is None


def test_parse_reply():
    payload = parse_reply(reply(group=GROUP_ID), OWN)
    assert payload["message"] == "c'est fait"
    assert payload["target_timestamp"] == 1797404400214
    assert payload["target_text"] == "Médicament à donner"
    assert payload["target_is_own"] is True
    assert payload["recipient"] == group_recipient(GROUP_ID)


def test_parse_reply_ignores_plain_messages_and_reactions():
    assert parse_reply(envelope({"message": "hello"}), OWN) is None
    assert parse_reply(reaction(), OWN) is None


def test_account_defaults_to_own_number():
    data = reaction()
    del data["account"]
    assert parse_reaction(data, OWN)["account"] == OWN


UUID_OWN = "f7ed0a67-e5b9-46c9-b381-dde4e4f16b9f"


def test_own_number_recognised_whatever_its_formatting():
    for configured in ("15550000000", "+1 555 000 0000", "+1-555-000-0000"):
        assert parse_reaction(reaction(), configured)["target_is_own"] is True
    assert (
        parse_reaction(reaction(target=FRIEND), "15550000000")["target_is_own"] is False
    )


def test_own_number_recognised_from_envelope_account():
    # Configured number unusable, but signal-cli says which account received it.
    assert parse_reaction(reaction(), "")["target_is_own"] is True


def test_own_uuid_learnt_then_recognised():
    own_ids = {OWN}
    first = reaction()
    first["envelope"]["dataMessage"]["reaction"]["targetAuthorUuid"] = UUID_OWN
    assert parse_reaction(first, own_ids)["target_is_own"] is True
    assert UUID_OWN in own_ids

    # Later envelope with the author by UUID only, and no account field.
    later = reaction()
    del later["account"]
    react = later["envelope"]["dataMessage"]["reaction"]
    react["targetAuthorNumber"] = None
    react["targetAuthor"] = UUID_OWN
    react["targetAuthorUuid"] = None
    payload = parse_reaction(later, own_ids)
    assert payload["target_author"] == UUID_OWN
    assert payload["target_is_own"] is True
    # A plain string is not learnt into (nothing to mutate) and does not match.
    assert parse_reaction(later, OWN)["target_is_own"] is False


def test_reply_with_only_a_photo():
    data = reply(text=None)
    data["envelope"]["dataMessage"]["attachments"] = [{"contentType": "image/jpeg"}]
    assert is_reply(data)
    assert not is_text_message(data)
    payload = parse_reply(data, OWN)
    assert payload["message"] == ""
    assert payload["attachments"] == 1
    assert payload["target_is_own"] is True
    assert parse_reply(reply(), OWN)["attachments"] == 0
