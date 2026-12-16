# Signal Gateway

[![GitHub Actions Workflow Status](https://img.shields.io/github/actions/workflow/status/enavarro222/signal-gateway/ci.yml?branch=main&style=flat-square&label=tests)](https://github.com/enavarro222/signal-gateway/actions)
[![codecov](https://img.shields.io/codecov/c/github/enavarro222/signal-gateway?style=flat-square)](https://codecov.io/gh/enavarro222/signal-gateway)
[![License](https://img.shields.io/github/license/enavarro222/signal-gateway?style=flat-square)](LICENSE)
[![HACS](https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=flat-square)](https://github.com/hacs/integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12+-41BDF5.svg?style=flat-square)](https://www.home-assistant.io/)
[![Python](https://img.shields.io/badge/Python-3.13+-3776AB.svg?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)

Signal Gateway is a custom integration that provides an alternative for integrating Signal with Home Assistant.
The main difference with the official [Signal Messenger](https://www.home-assistant.io/integrations/signal_messenger/) integration
is the ability to receive messages from Signal Messenger REST API in real time using WebSockets.

## Features

- ✨ **Notification Service** - Send Signal messages from Home Assistant (asynchronous REST API)
- 🏷️ **Message timestamps & reactions** - `signal_gateway.send_message` returns the sent message timestamp, `signal_gateway.send_reaction` reacts to a message, `signal_gateway.delete_message` deletes it for everyone
- 📱 **Message Reception** - WebSocket listener to capture incoming messages, with a keepalive ping and automatic reconnection (it never gives up while the API is down)
- 🔄 **Home Assistant Events** - Automatic relay to `signal_received` events, plus `signal_gateway_reaction` and `signal_gateway_reply` for emoji reactions and quoted replies
- ⚡ **Asynchronous** - Uses `aiohttp` for optimal performance
- 🚀 **No External Dependencies** - No additional Python packages required

## Installation

### Via HACS

1. Add this repository to HACS as a custom repository
2. Search for "Signal Gateway" in HACS
3. Install the integration
4. Restart Home Assistant

### Manual Installation

1. Copy the `custom_components/signal_gateway` directory into your Home Assistant `custom_components` folder
2. Restart Home Assistant

## Quick Setup

1. Go to **Settings > Devices and Services > Add Integration**
2. Search for "Signal Gateway"
3. Configure:
   - **Name**: The name of your Signal Gateway integration (default: "Signal")
   - **Signal CLI API URL**: URL of your signal-cli-rest-api server (e.g., `http://localhost:8080`)
   - **Phone Number**: Your Signal sender number in international format with country code (e.g., `+33612345678`)
   - **Default Recipients** (optional): Phone numbers to send to by default (one per line, e.g., `+33687654321`)
   - **Enable WebSocket listener**: Enable to receive incoming messages in real-time

### Migrating from Official Signal Messenger Integration

If you're replacing the official [Signal Messenger](https://www.home-assistant.io/integrations/signal_messenger/) integration:

1. **Remove the official integration** from your `configuration.yaml`:
   ```yaml
   # Remove or comment out these lines in notify section:
   notify:
   # - name: signal
   #    platform: signal_messenger
   #    url: "http://127.0.0.1:8080"
   #    number: "+33612345678"
   #    recipients:
   #      - "+33687654321"
   ```

2. **Restart Home Assistant** to unload the official integration

3. **Install Signal Gateway** following the Quick Setup above

4. **Name your service "Signal"** during configuration - this ensures the notification service is named `notify.signal`, maintaining compatibility with existing automations

5. **Your existing automations will work without changes** - all calls to `notify.signal` will automatically use Signal Gateway instead of the official integration

**Note:** Signal Gateway uses the same signal-cli-rest-api backend, so no changes to your Signal server setup are needed.

## Usage

### Send a Message (Notification Service)

The integration creates a notification service named based on your configured integration name (e.g., `notify.signal` for default name).

**Basic message:**
```yaml
service: notify.signal
data:
  message: "Hello from Home Assistant!"
  target: "+33612345678"
```

**With title:**
```yaml
service: notify.signal
data:
  title: "Alert"
  message: "Temperature is above threshold!"
  target: "+33612345678"
```

**Multiple recipients:**
```yaml
service: notify.signal
data:
  message: "Notification for multiple people"
  target:
    - "+33612345678"
    - "+33687654321"
```

**Send to a group:**
```yaml
service: notify.signal
data:
  message: "Hello everyone in the group!"
  target: "group.Wm1GclpXZHliM1Z3YVdSbWIzSmtiMk4xYldWdWRHRjBhVzl1TURBd01EQT0="
```

> **Note:** To get your group ID, call the signal-cli-rest-api endpoint:
> `GET http://your-api:8080/v1/groups/+yourphonenumber`
> Use the `id` field (starts with `group.`), not the `internal_id`.

**With local file attachments:**
```yaml
service: notify.signal
data:
  message: "Check this camera snapshot"
  target: "+33612345678"
  data:
    attachments:
      - "/config/www/camera_snapshot.jpg"
      - "/config/www/photo.png"
```

**With URL attachments:**
```yaml
service: notify.signal
data:
  message: "Weather map"
  target: "+33612345678"
  data:
    urls:
      - "https://example.com/weather_map.png"
    verify_ssl: true  # Optional, default is true
```

**Combining local files and URLs:**
```yaml
service: notify.signal
data:
  message: "Multiple attachments"
  target: "+33612345678"
  data:
    attachments:
      - "/config/www/local_file.jpg"
    urls:
      - "https://example.com/remote_image.png"
```

**Using default recipients** (if configured):
```yaml
service: notify.signal
data:
  message: "This goes to default recipients"
```

### Get the Message Timestamp and React to a Message (Actions)

`notify.<name>` cannot return data, so the integration also provides three actions in its own domain:

- `signal_gateway.send_message` sends a text message to **one** target and returns its Signal `timestamp` (ms). That timestamp identifies the message: keep it to react to the message later, or to recognize a reaction/quote that targets it.
- `signal_gateway.send_reaction` adds (or, with `remove: true`, removes) an emoji reaction on a message identified by its timestamp. `target_author` defaults to the integration's own number, i.e. reacting to a message Home Assistant sent.
- `signal_gateway.delete_message` deletes for everyone (like "Delete for everyone" in the Signal apps) a message the integration's account sent, identified by its `target` conversation and its `target_timestamp`.

All three take an optional `config_entry_id`, needed only when several Signal Gateway entries are configured.

```yaml
# Send, and keep the timestamp
- action: signal_gateway.send_message
  data:
    target: "group.Wm1GclpXZH..."
    message: "🧺 The washing machine is done"
  response_variable: sent
- action: input_text.set_value
  target:
    entity_id: input_text.washer_message_timestamp
  data:
    value: "{{ sent.timestamp }}"

# Later: mark that message as handled
- action: signal_gateway.send_reaction
  data:
    target: "group.Wm1GclpXZH..."
    emoji: "✅"
    target_timestamp: "{{ states('input_text.washer_message_timestamp') }}"

# Or remove the message once it is no longer relevant
- action: signal_gateway.delete_message
  data:
    target: "group.Wm1GclpXZH..."
    target_timestamp: "{{ states('input_text.washer_message_timestamp') }}"
```

Response of `signal_gateway.send_message`: `{"target": "group.Wm1GclpXZH...", "timestamp": 1795037877123}` (`timestamp` is `null` if the API did not return one).

### Text Formatting

Signal Gateway supports **styled text formatting** (similar to Markdown) when explicitly enabled:

**Formatting syntax** (requires `text_mode: "styled"`):
- `*text*` → *italic text*
- `**text**` → **bold text**
- `~text~` → ~~strikethrough text~~
- `` `text` `` → `monospace text`
- `||text||` → spoiler text (hidden until clicked)

**Example with formatted text:**
```yaml
service: notify.signal
data:
  message: |
    **Alert!** Temperature is *above* threshold.
    Current value: `25.5°C`
    ~Old value: 20°C~
  target: "+33612345678"
  data:
    text_mode: "styled"  # Enable formatting
```

**Default behavior** (plain text mode):
```yaml
service: notify.signal
data:
  message: "**This will be sent as-is, not bold**"
  target: "+33612345678"
  # text_mode defaults to "normal" for compatibility with official integration
```

> **Note:** The default `text_mode` is `"normal"` (plain text) for compatibility with the official Signal Messenger integration. Set `text_mode: "styled"` to enable markdown-like formatting.

### Receive Messages (Event Automation)

When WebSocket listener is enabled, each incoming text message fires a
`signal_received` event. Its data is the envelope as signal-cli-rest-api sends
it: the text is in `envelope.dataMessage.message`, the sender in
`envelope.sourceNumber` (or `envelope.sourceUuid`), the group, if any, in
`envelope.dataMessage.groupInfo.groupId`.

```yaml
automation:
  - alias: "Log received Signal messages"
    triggers:
      - trigger: event
        event_type: signal_received
    actions:
      - action: logger.log
        data:
          message: "Message received: {{ trigger.event.data }}"
```

**Example - Respond to specific message:**
```yaml
automation:
  - alias: "Respond to home command"
    triggers:
      - trigger: event
        event_type: signal_received
    conditions:
      - condition: template
        value_template: >
          {{ 'home' in trigger.event.data.envelope.dataMessage.message | lower }}
    actions:
      - action: notify.signal
        data:
          message: "Welcome home!"
          target: "{{ trigger.event.data.envelope.sourceNumber }}"
```

### Reactions and Quoted Replies

Emoji reactions fire a `signal_gateway_reaction` event, quoted replies a
`signal_gateway_reply` event (a reply with text also fires `signal_received`;
reactions and replies with only a photo or a sticker do not). Their data is flat:

| Field | Description |
|-------|-------------|
| `source`, `source_number`, `source_uuid`, `source_name` | Who reacted or replied |
| `group_id` | Group internal id, empty for a direct message |
| `recipient` | Where to answer (`target` of `send_message` / `send_reaction`): `group.…` or the sender's number |
| `timestamp` | Timestamp (ms) of the reaction or reply |
| `target_author`, `target_timestamp` | Author and sent timestamp (ms) of the targeted message |
| `target_is_own` | `true` when the targeted message was sent by this integration's number |
| `emoji`, `remove` | Reaction only: the emoji, and whether it was removed |
| `message`, `target_text` | Reply only: the reply text (empty for a photo or sticker without text), and the quoted text |
| `attachments` | Reply only: number of attachments sent with the reply |

The integration recognises its own messages by its phone number, whatever its
formatting, and by the account's UUID once it has seen it.

`target_timestamp` is the timestamp `signal_gateway.send_message` returns, so an
automation can tell which of its messages was acknowledged:

```yaml
automation:
  - alias: "Acknowledge a reminder with a reaction"
    triggers:
      - trigger: event
        event_type: signal_gateway_reaction
        event_data:
          target_is_own: true
          remove: false
    conditions:
      - condition: template
        value_template: >
          {{ trigger.event.data.target_timestamp == states('input_text.reminder_ts') | int(0) }}
    actions:
      - action: signal_gateway.send_reaction
        data:
          target: "{{ trigger.event.data.recipient }}"
          emoji: "✅"
          target_timestamp: "{{ trigger.event.data.target_timestamp }}"
```

## Configuration

### Attachment Support

The integration supports two types of attachments:

**Local Files:**
- Provide absolute file paths accessible from Home Assistant
- Files are automatically validated (existence, readability)
- Automatically encoded to base64 before sending
- Supports `file://` URL scheme (automatically stripped)

**Remote URLs:**
- Download files from HTTP/HTTPS URLs
- Maximum download size: 50 MB per file
- SSL certificate verification (can be disabled with `verify_ssl: false`)
- Files are downloaded and encoded to base64 automatically

**Important Notes:**
- Both attachment types can be combined in a single message
- All files (local and remote) are base64-encoded automatically


### Multiple Instances

You can configure multiple Signal Gateway instances with different names to use different Signal accounts:

1. Add another integration instance with a unique name (e.g., "Signal Work")
2. This creates a separate service: `notify.signal_work`

### Updating Configuration

To modify your configuration:
1. Go to **Settings > Devices and Services**
2. Find your Signal Gateway integration
3. Click **Configure** to update settings
4. The integration will automatically reload with new settings

## Requirements

- Home Assistant 2024.1.0 or higher
- [signal-cli-rest-api](https://github.com/bbernhard/signal-cli-rest-api) server running and accessible
  - You can use the [Home Assistant Add-on](https://github.com/haberda/hassio_addons) to easily run signal-cli-rest-api
  - **Important:** You must first register/configure a phone number in signal-cli-rest-api before using this integration. See the [setup guide](https://github.com/bbernhard/signal-cli-rest-api/blob/master/doc/HOMEASSISTANT.md#set-up-a-phone-number) for instructions.

## Links / Documentation

- [signal-cli-rest-api API Documentation](https://bbernhard.github.io/signal-cli-rest-api/#/)
- [signal-cli-rest-api Home Assistant Add-on](https://github.com/haberda/hassio_addons)
- [Phone Number Registration Guide](https://github.com/bbernhard/signal-cli-rest-api/blob/master/doc/HOMEASSISTANT.md#set-up-a-phone-number)
- [aiohttp WebSocket Client Documentation](https://docs.aiohttp.org/en/stable/client_quickstart.html#websockets)

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Support

For issues and questions, visit the [Issues](https://github.com/enavarro222/signal-gateway/issues) page.

## Contributions

Contributions are welcome! Feel free to submit pull requests.

### Development Setup

To set up the development environment:

1. Clone the repository
2. Install dependencies: `pip install -r requirements-dev.txt`
3. Install git hooks: `make install-hooks`
4. Run tests: `make tests`

The git hooks will automatically run code formatting (black), linting (pylint), and type checking (mypy) before each commit.
**Available Make targets:**
- `make check` - Run all code quality checks (format + lint)
- `make format` - Check code formatting with black
- `make lint` - Run pylint and mypy
- `make tests` - Run test suite with coverage
- `make install-hooks` - Install git pre-commit hooks
- `make run` - Start Home Assistant for development
