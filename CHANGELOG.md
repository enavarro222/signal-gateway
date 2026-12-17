# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.3.0] - 2026-12-17

Platinum level of the Home Assistant integration quality scale
(`quality_scale.yaml` lists every rule).

### Removed

- **Breaking:** the `notify.<name>` service. Use `signal_gateway.send_message`
  (same `message`, `target`, `title`; `data.attachments`, `data.urls`,
  `data.verify_ssl`, `data.text_mode` become top-level fields), or the new
  `notify` entity for the default recipients. See *Migrating from 0.2* in the README.
- The *Name* setting: the entry is titled after its number.

### Added

- `signal_gateway.send_message`: several targets, default recipients when there
  is no target, `title`, attachments (local files and URLs), `text_mode`; returns
  the timestamp of each sent message (`messages`).
- `notify` entity sending to the default recipients (`notify.send_message`).
- *Message reception* diagnostic binary sensor, on while the WebSocket is open.
- Setup checks the server and that the number is registered on it; one entry per
  number; reconfigure flow to change the URL; options flow for message reception
  and default recipients.
- Repair issue when message reception is on but the server is not in `json-rpc` mode.
- Diagnostics (numbers redacted), service device with the server version,
  translated errors (English, French), entity and action icons, brand icon.
- Migration of 0.2 entries (version 1 → 2).

### Changed

- Actions raise translated errors when Signal cannot be reached or refuses the
  request, instead of failing silently.
- Local attachments must be in a folder allowed by `allowlist_external_dirs`, are
  read without blocking the event loop, and are limited to 50 MB like downloads.
- The setup fails with *not ready* (retried) while the server is unreachable, and
  with an error when the number is not registered.
- A WebSocket outage is logged once as a warning, and its end as an info message.
- Requires Home Assistant 2026.10.

### Development

- Tests rewritten on `pytest-homeassistant-custom-component` (coverage ≥ 95 %),
  ruff and `mypy --strict`, quality scale check with hassfest in CI.

## [0.2.0] - 2026-11-18

### Added

- **`signal_gateway.send_message` action**: sends a text message to one target and returns the Signal timestamp of the sent message (`response_variable`)
- **`signal_gateway.send_reaction` action**: adds or removes an emoji reaction on a message identified by its timestamp (author defaults to the integration's own number)
- **`signal_gateway.delete_message` action**: deletes for everyone a message the integration's account sent, identified by its timestamp
- **`signal_gateway_reaction` event**: fired for each emoji reaction (added or removed) received, with the emoji, the sender, the conversation (`group_id`, ready-to-use `recipient`) and the targeted message (`target_author`, `target_timestamp`, `target_is_own`)
- **`signal_gateway_reply` event**: fired for each quoted reply, with the reply text and the quoted message (`target_timestamp`, `target_text`, `target_is_own`); the raw `signal_received` event is still fired as well (text replies only); a reply with only a photo or a sticker fires `signal_gateway_reply` with an empty `message`
- `target_is_own` recognises the integration's account whatever the formatting of its number, by the envelope's `account` field, and by the account's UUID once seen

### Changed

- **WebSocket listener**: pings the connection every 20 s, so a half-open connection (signal-cli-rest-api restarted) is detected and reopened, and retries forever with a delay doubling from 5 s up to 60 s instead of giving up after 10 attempts; a connection closed less than 30 s after opening counts as a failed attempt, so it backs off too

### Fixed

- Reloading the entry no longer stacks one more update listener each time (the reload goes through Home Assistant, which removes it)
- Cancelling the WebSocket listener task is no longer swallowed (it used to reconnect)
- README: the `signal_received` examples read `data.message` and `data.sender`, which do not exist; the event data is the raw envelope (`data.envelope.dataMessage.message`, `data.envelope.sourceNumber`)

## [0.1.0] - 2026-02-01

### Added

- **Text formatting support**: Send messages with markdown-like formatting using `text_mode` parameter
  - `normal` mode: Plain text (default for compatibility)
  - `styled` mode: Supports **bold**, *italic*, ~strikethrough~, `monospace`, ||spoiler||
- **Attachment support**: Send files via local paths or URLs
  - Local file attachments with automatic base64 encoding
  - URL-based attachments with download and verification
  - SSL verification control with `verify_ssl` parameter
  - File size validation (50 MB limit)
- **WebSocket support**: Listen for incoming Signal messages and fire Home Assistant events
  - Real-time message reception
  - Automatic reconnection handling
- **Config flow**: Easy setup through Home Assistant UI
  - User-friendly configuration interface
  - Service name customization
  - Default recipients configuration
- **Service parameter structure**: Compatible with official Signal Messenger integration
  - Nested `data` parameter for attachments, urls, verify_ssl, and text_mode
  - Easy migration path from/to official integration
- **CI/CD pipeline**: Automated testing and quality checks with GitHub Actions
- **Comprehensive test suite**: 93% code coverage with structured test organization
- **Code quality tools**: Full type checking (mypy), linting (pylint), formatting (black)

**Requirements**: Home Assistant 2024.12.0+, Python 3.13+, signal-cli-rest-api server
