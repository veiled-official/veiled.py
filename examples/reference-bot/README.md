# Veiled Reference Bot (`veiled.py`)

An open-source reference bot demonstrating Veiled's Bot API v10 capabilities with `veiled.py`:

- **Slash Commands** (`app_commands.CommandTree`)
- **Embeds, Buttons & Modals** (`/panel`, `WelcomePanel`, `FeedbackModal`)
- **Moderation** (`/timeout`, `/kick`, `/ban` with `X-Audit-Log-Reason`)
- **AutoMod** (`/automod-list`, `/automod-block`)
- **Soundboard** (`/soundboard`)
- **Polls** (`/poll-voters`, `/poll-expire`)
- **Audit Logs** (`/audit-logs`)
- **Voice / Music** (`/play` via optional `veilink`)

## Quick Start

```bash
pip install veiled.py
# Optional for /play voice playback:
pip install veilink

export VEILED_BOT_TOKEN="your-bot-token"
python examples/reference-bot/bot.py
```

### Optional Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `VEILED_BOT_TOKEN` | *(required)* | Bot token from the Veiled developer portal |
| `VEILINK_HOST` | `http://127.0.0.1:2333` | Veilink / Lavalink-compatible node URI |
| `VEILINK_PASSWORD` | `youshallnotpass` | Veilink node password |
