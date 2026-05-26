# SAAS Bot

Full-featured Discord bot with TTS, music, moderation, giveaways, ticket system, patrol training, leaderboards, and a desktop control panel.

## Features

- **TTS** — Text-to-Speech in 30+ languages with slang expansion
- **Music** — YouTube audio playback with playlists and Spotify import
- **Moderation** — Warn, massban, unmassban, logging
- **Giveaways** — Create and manage giveaways
- **Ticket System** — User-submitted ticket management
- **Patrol Training** — Track patrol training sessions with XP
- **Recruit System** — Track recruiter performance
- **Leaderboards** — XP and activity leaderboards
- **Dashboard** — Desktop PyQt6 control panel for monitoring
## Requirements

- Python 3.10+
- Discord Bot Token(s) — main bot + optional TTS bot + optional music bot
- [Rust](https://rustup.rs/) (to build `tts_engine`)
- [maturin](https://github.com/PyO3/maturin) (`pip install maturin`)

## Quick Setup

### 1. Clone

```bash
git clone https://github.com/Kruewa/saas-bot.git
cd saas-bot
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt
pip install maturin
```

### 2. Build tts_engine

```bash
cd tts_engine
maturin develop --release
cd ..
```

### 3. Configure

```bash
cp .env.example .env
```

Edit `.env` and fill in at minimum:

| Variable | Description |
|----------|-------------|
| `DISCORD_TOKEN` | Main bot token (required) |
| `DISCORD_TOKEN2` | TTS-only bot token (optional) |
| `MUSIC_DISCORD_TOKEN` | Music bot token (optional) |

All channel/role/user IDs default to `0` (disabled). Set them in `.env` to enable features.

### 4. Run

```bash
python bot.py          # Main bot
# python tts_bot.py    # Separate TTS-only bot (if DISCORD_TOKEN2 is set)
# python music_bot.py  # Separate music bot (if MUSIC_DISCORD_TOKEN is set)
```

## Dashboard (Optional)

```bash
python run_dashboard.py
```

Requires PyQt6: `pip install PyQt6`

## Project Structure

```
├── bot.py                 # Main bot (slash commands)
├── tts_bot.py             # TTS-only prefix bot
├── music_bot.py           # Music bot
├── config.py              # Environment variable config
├── core_db.py             # SQLite database backend
├── tts_engine/            # Rust PyO3 module (maturin)
├── dashboard/             # PyQt6 desktop control panel
├── tests/                 # Test suite
└── .env.example           # Environment variable template
```

## License

Personal Use License — see [LICENSE](LICENSE). You may use this software personally. Redistribution, sharing, selling, or public hosting is prohibited.
