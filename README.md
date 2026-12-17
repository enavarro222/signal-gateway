# Signal Gateway

[![Tests](https://img.shields.io/github/actions/workflow/status/enavarro222/signal-gateway/ci.yml?branch=main&style=flat-square&label=tests)](https://github.com/enavarro222/signal-gateway/actions)
[![License](https://img.shields.io/github/license/enavarro222/signal-gateway?style=flat-square)](LICENSE)
[![HACS](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=flat-square)](https://hacs.xyz/docs/faq/custom_repositories/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.10+-41BDF5.svg?style=flat-square)](https://www.home-assistant.io/)
[![Quality scale](https://img.shields.io/badge/quality%20scale-platinum-e5e4e2.svg?style=flat-square)](custom_components/signal_gateway/quality_scale.yaml)

Signal Gateway connects Home Assistant to a
[signal-cli-rest-api](https://github.com/bbernhard/signal-cli-rest-api) server,
to **send** Signal messages and to **receive** them in real time.

Compared with the core [Signal Messenger](https://www.home-assistant.io/integrations/signal_messenger/)
integration, it is set up from the UI, receives messages over a WebSocket
(push, no polling), and lets automations work with individual messages: get the
timestamp of a sent message, react to it, delete it, and be told when someone
reacts to it or quotes it.

## What it is for

- Notifications to a person or a group: alarms, reminders, appliance cycles,
  daily summaries, with pictures (camera snapshots) attached.
- Two-way conversations: an automation sends a reminder, the person answers with
  a 👍 reaction or a quoted reply, the automation marks it done with a ✅.
- Commands: react to keywords in incoming messages.
- Tidy conversations: delete a message for everyone once it is out of date.

## Requirements

- Home Assistant 2026.10 or later.
- A signal-cli-rest-api server with a registered Signal number
  ([registration guide](https://github.com/bbernhard/signal-cli-rest-api/blob/master/doc/HOMEASSISTANT.md#set-up-a-phone-number)).
  The [add-on](https://github.com/haberda/hassio_addons) is the simplest way to
  run it next to Home Assistant.
- To receive messages, the server must run in `json-rpc` mode (`MODE=json-rpc`).
  Sending works in every mode.

## Installation

### HACS

1. In HACS, add `https://github.com/enavarro222/signal-gateway` as a custom
   repository of type *Integration*.
2. Install **Signal Gateway** and restart Home Assistant.

### Manual

1. Copy `custom_components/signal_gateway` into the `custom_components` folder of
   your configuration.
2. Restart Home Assistant.

## Setup

**Settings → Devices & services → Add integration → Signal Gateway**, then enter:

| Field | Description |
|-------|-------------|
| API URL | URL of the signal-cli-rest-api server, e.g. `http://192.168.1.10:8080` |
| Phone number | The Signal number registered on that server, in international format (`+33612345678`) |

The integration checks that the server answers and that the number is
registered on it before creating the entry. One entry per number: add the
integration again to use a second number.

To change the URL later (new server address), use **Reconfigure** on the entry.
The number of an entry cannot change: add a new entry instead.

### Options

**Configure** on the entry:

| Option | Default | Description |
|--------|---------|-------------|
| Receive messages | on | Keep a WebSocket open to the server and fire the events below |
| Default recipients | none | Numbers or `group.…` ids, one per line, used when an action has no `target`; they also enable the `notify` entity |

Changing an option reloads the entry.

## Entities

Each entry has one service device, which shows the server version and links to
its URL, with these entities:

| Entity | When | Description |
|--------|------|-------------|
| Notify (e.g. `notify.signal_33612345678`) | default recipients are set | Sends to the default recipients with the standard `notify.send_message` action (`message`, `title`) |
| Message reception (binary sensor, diagnostic) | message reception is on | On while the WebSocket to the server is open |

## Actions

All actions take an optional `config_entry_id`, needed only when several
entries are loaded. They raise an error when Signal refuses the request or
cannot be reached: add `continue_on_error: true` to the step if the rest of the
automation must run anyway.

### `signal_gateway.send_message`

| Field | Description |
|-------|-------------|
| `target` | One or more numbers (`+33612345678`) or group ids (`group.…`). Defaults to the default recipients |
| `message` | Text to send (required) |
| `title` | Optional first line, put before the message |
| `attachments` | Local files to attach. Their folder must be allowed by [`allowlist_external_dirs`](https://www.home-assistant.io/integrations/homeassistant/#allowlist_external_dirs) (`/config/www` and the media folders are by default) |
| `urls` | Files to download and attach |
| `verify_ssl` | Check the certificate of `urls` (default `true`) |
| `text_mode` | `normal` (default) or `styled`: `**bold**`, `*italic*`, `~strike~`, `` `mono` ``, `\|\|spoiler\|\|` |

Each attachment can be up to 50 MB. The message is sent to every target, even if
one of them fails; the action then raises an error naming the failed targets.

The action returns the Signal timestamp of what it sent. The timestamp
identifies the message: keep it to react to the message, delete it, or recognise
a reaction or a reply to it.

```yaml
- action: signal_gateway.send_message
  data:
    target: "group.Wm1GclpXZH..."
    message: "🧺 The washing machine is done"
  response_variable: sent
# sent = {"target": "group.Wm1GclpXZH...", "timestamp": 1795037877123,
#         "messages": [{"target": "group.Wm1GclpXZH...", "timestamp": 1795037877123}]}
# "messages" has one item per target; "target" and "timestamp" repeat the first one.
- action: input_text.set_value
  target:
    entity_id: input_text.washer_message_timestamp
  data:
    value: "{{ sent.timestamp }}"
```

With a camera snapshot:

```yaml
- action: camera.snapshot
  target:
    entity_id: camera.front_door
  data:
    filename: /config/www/snapshots/front_door.jpg
- action: signal_gateway.send_message
  data:
    target: "+33612345678"
    message: "Someone rang the doorbell"
    attachments: /config/www/snapshots/front_door.jpg
```

To find a group id, call `GET <API URL>/v1/groups/<number>` on the server and use
the `id` field (it starts with `group.`), not `internal_id`.

### `signal_gateway.send_reaction`

Adds an emoji reaction to a message, or removes it with `remove: true`.

| Field | Description |
|-------|-------------|
| `target` | The conversation: number or `group.…` id |
| `emoji` | The emoji |
| `target_timestamp` | Timestamp of the message |
| `target_author` | Author of the message; defaults to the integration's own number |
| `remove` | Remove the reaction instead of adding it |

```yaml
- action: signal_gateway.send_reaction
  data:
    target: "group.Wm1GclpXZH..."
    emoji: "✅"
    target_timestamp: "{{ states('input_text.washer_message_timestamp') }}"
```

### `signal_gateway.delete_message`

Deletes for everyone a message this number sent (like *Delete for everyone* in
the Signal apps), identified by `target` and `target_timestamp`. Signal only
accepts it for a limited time after sending.

## Events

Fired only while message reception is on.

### `signal_received`

Each incoming text message. The data is the envelope as signal-cli-rest-api
sends it: the text is `envelope.dataMessage.message`, the sender
`envelope.sourceNumber` (or `envelope.sourceUuid`), the group, if any,
`envelope.dataMessage.groupInfo.groupId`.

```yaml
triggers:
  - trigger: event
    event_type: signal_received
conditions:
  - "{{ 'home' in (trigger.event.data.envelope.dataMessage.message or '') | lower }}"
actions:
  - action: signal_gateway.send_message
    data:
      target: "{{ trigger.event.data.envelope.sourceNumber }}"
      message: "Welcome home!"
```

### `signal_gateway_reaction` and `signal_gateway_reply`

An emoji reaction fires `signal_gateway_reaction`; a quoted reply fires
`signal_gateway_reply` (a reply with text also fires `signal_received`). Their
data is flat:

| Field | Description |
|-------|-------------|
| `source`, `source_number`, `source_uuid`, `source_name` | Who reacted or replied |
| `group_id` | Group internal id, empty for a direct message |
| `recipient` | Where to answer (`target` of the actions): `group.…` or the sender's number |
| `timestamp` | Timestamp of the reaction or reply |
| `target_author`, `target_timestamp` | Author and timestamp of the targeted message |
| `target_is_own` | `true` when the targeted message was sent by this integration's number |
| `emoji`, `remove` | Reaction only: the emoji, and whether it was removed |
| `message`, `target_text` | Reply only: the reply text (empty for a photo or sticker alone), and the quoted text |
| `attachments` | Reply only: number of attachments sent with the reply |

`target_timestamp` is the timestamp `send_message` returned, so an automation can
tell which of its messages was acknowledged:

```yaml
triggers:
  - trigger: event
    event_type: signal_gateway_reaction
    event_data:
      target_is_own: true
      remove: false
conditions:
  - "{{ trigger.event.data.target_timestamp == states('input_text.reminder_ts') | int(0) }}"
actions:
  - action: signal_gateway.send_reaction
    data:
      target: "{{ trigger.event.data.recipient }}"
      emoji: "✅"
      target_timestamp: "{{ trigger.event.data.target_timestamp }}"
```

## Data updates

Sending is a direct call to the server. Receiving is push: the integration keeps
one WebSocket open, pings it every 20 seconds to detect a dead connection, and
reconnects forever, waiting 5 s then doubling up to 60 s between attempts. An
outage is logged once as a warning, and its end as an info message.

## Known limitations

- Receiving needs the server in `json-rpc` mode. In another mode the integration
  still sends, and shows a repair issue explaining how to fix it.
- Only text messages fire `signal_received`; receipts, typing indicators and
  sync messages are ignored. Attachments of incoming messages are not downloaded.
- One entry per Signal number, and one WebSocket per entry.
- `notify.send_message` has no `target`: use `signal_gateway.send_message` to
  choose the recipients.

## Troubleshooting

| Symptom | What to check |
|---------|---------------|
| Setup says it cannot connect | The URL is reachable from Home Assistant: `curl <API URL>/v1/about` from its host |
| *Account not registered* | `GET <API URL>/v1/accounts` lists the number exactly as entered |
| The reception sensor stays off | The server mode (repair issue); a proxy in between must allow WebSocket upgrades |
| An attachment is refused | Add its folder to `allowlist_external_dirs` |
| An action asks to choose an entry | Several entries are loaded: pass `config_entry_id` |

For more detail, turn on debug logging from the entry's menu, reproduce the
problem, then turn it off to download the log. The entry's diagnostics (server
version and mode, number of default recipients, WebSocket state, with numbers
redacted) are also useful in an issue.

## Migrating from 0.2

Version 0.3 replaces the `notify.<name>` service with the actions above. Replace

```yaml
- action: notify.signal
  data:
    message: "Hello"
    target: ["+33612345678"]
```

with

```yaml
- action: signal_gateway.send_message
  data:
    message: "Hello"
    target: "+33612345678"
```

`title` is kept; `data.attachments`, `data.urls`, `data.verify_ssl` and
`data.text_mode` become top-level fields. Existing entries are migrated on the
first start: the options move to the options flow and the name is dropped. The
actions raise an error when sending fails: add `continue_on_error: true` where an
automation must go on anyway.

## Removal

1. **Settings → Devices & services → Signal Gateway → ⋮ → Delete**.
2. Remove `custom_components/signal_gateway` (or uninstall it in HACS) and
   restart Home Assistant.

Nothing is left behind; the Signal account stays registered on the server.

## Development

```bash
make venv     # .venv with pytest-homeassistant-custom-component, ruff, mypy
make check    # ruff, mypy --strict, tests (coverage ≥ 95 %), quality scale (Docker)
make run      # Home Assistant with this integration, for manual testing
```

The quality scale check runs hassfest's `quality_scale` validation, which
hassfest skips for custom integrations, inside the official hassfest image.

## License

MIT, see [LICENSE](LICENSE). Issues and pull requests are welcome on
[GitHub](https://github.com/enavarro222/signal-gateway/issues).
