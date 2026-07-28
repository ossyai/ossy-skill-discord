# Jarvis Discord Skill

A lightweight webhook handler that connects a "Jarvis"-style assistant to [Discord](https://discord.com/), letting you send plain messages, rich embeds, alerts, and text-to-speech messages to a Discord channel via natural-language commands.

Built as a single `BaseHTTPRequestHandler`-based Python script with no external dependencies — just the standard library.

## Features

- **Plain messages** — post text to a channel, with optional `@everyone` / `@here` mentions
- **Rich embeds** — title, description, and color (named colors, hex codes, or raw integers)
- **Alerts** — auto-pings `@here` and wraps the message in a red "⚠️ Alert" embed
- **Text-to-speech** — sends a message with Discord's TTS flag enabled

## How it works

1. A POST request comes in with your Discord webhook URL and a `params` object (typically produced upstream by an intent-detection layer, but plain fields work too).
2. `detect_action()` figures out what to send, in priority order:
   - explicit `action` field
   - keyword matching against `intent` / `message` (e.g. "alert", "embed", "tts")
   - defaults to a plain message
3. The matching handler method builds the Discord payload and POSTs it to your webhook.

## Setup

### 1. Create a Discord webhook

1. In Discord, go to the target channel's **Settings → Integrations → Webhooks**.
2. Click **New Webhook**, name it (e.g. "Jarvis"), and copy the **Webhook URL**.
3. It should look like `https://discord.com/api/webhooks/…`.

### 2. Deploy the handler

This is written as a standard Python `http.server` handler, so it can be dropped into any environment that expects that interface (e.g. a serverless function using a `BaseHTTPRequestHandler` adapter, such as Vercel's Python runtime). No third-party packages are required.

### 3. Send requests

POST a JSON body shaped like:

```json
{
  "auth_tokens": {
    "api_key": "https://discord.com/api/webhooks/xxxxx/yyyyy"
  },
  "action": "send_message",
  "params": {
    "message": "send: deploy finished successfully"
  }
}
```

`action` is optional — if omitted or set to `"execute"`, the handler will infer the intended action from `params`.

> Note: the Discord webhook URL is passed as the `api_key` field — there's no separate "webhook" field.

## Supported actions

| Action | Description |
|---|---|
| `send_message` | Send a plain text message (supports `@everyone` / `@here`) |
| `send_embed` | Send a rich embed with title, description, and color |
| `send_alert` | Send an urgent embed, auto-pinging `@here` |
| `send_tts` | Send a message with text-to-speech enabled |

## Request parameters

The `params` object can include any of:

- `message` — raw user message (used for keyword/pattern fallback parsing)
- `intent` — structured hint from an upstream NLU layer
- `content` — explicit message/description text
- `title` — explicit embed title
- `description` — explicit embed description
- `color` — embed color as a name (`red`, `blue`, `purple`, etc.), a hex string (`#ff0000`), or an integer

Including the literal text `@everyone` or `@here` in the message will carry that mention through to plain messages.

## Response format

Every response is `HTTP 200` with a JSON body:

```json
{
  "success": true,
  "message": "✅ Sent to Discord: \"deploy finished successfully\""
}
```

Errors (missing/invalid webhook URL, Discord API errors, unexpected exceptions) are also returned as `200` with `"success": false` and a descriptive `message`, so the calling layer can surface them directly without special-casing HTTP status codes.

## Notes & limitations

- Validates that the webhook URL starts with `https://discord.com/api/webhooks/` before sending.
- Discord returns `204 No Content` on a successful webhook post — this is handled explicitly as success, not an error.
- Message/description previews in responses are truncated (60–80 characters) for readability.
- No authentication is performed by this handler itself beyond requiring a webhook URL in the request body — put it behind your own auth/gateway if exposing it publicly. Treat your webhook URL like a secret: anyone with it can post to your channel.
