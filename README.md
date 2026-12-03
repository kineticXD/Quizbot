<div align="center">

# 🌸 Shikimori Quiz Studio™

**A fast, owner-controlled Telegram quiz platform — create, schedule, and run interactive group & DM quizzes with live leaderboards and personal analytics.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![PTB](https://img.shields.io/badge/python--telegram--bot-22.8-0088CC?logo=telegram)](https://python-telegram-bot.org)
[![MongoDB](https://img.shields.io/badge/MongoDB-Atlas-47A248?logo=mongodb)](https://mongodb.com)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Created & Owned by [@NotSoErudite](https://t.me/NotSoErudite) (Mukesh)™**

</div>

---

## ✨ Features

- **Quiz Creation & Imports:** Create quizzes via text, forwarded polls, `.txt`/`.json`/`.pdf`/`.docx` files, or AI-powered source-to-quiz generation (`/create`, `/sourcequiz`, `/aiquiz`, `/pdfquiz`).
- **Owner-Locked Control + Open Participant Scoring:** With `OWNER_ONLY=true` (`OWNER_ID=7889403389`), only the owner can create, start, skip, stop, or manage quizzes—while group participants' poll votes are scored automatically.
- **Clean Group Leaderboards & Top-3 Tags:** Rich Markdown leaderboard cards (`Shikimori Quiz Studio™`) with automatic post-quiz congratulations tagging the top 3 performers.
- **Personal DM Stats & Mistake Review:** Any participant can open the bot in DM (`/start`, `/mystats`, `/mistakes`) to view their total correct/wrong answers, overall accuracy `%`, best score, and saved mistakes.
- **Timed & Permanent Poll Quizzes:** `/pollquiz`, `/pollsettings`, `/polltarget` (forum topics), and persistent MongoDB-backed `/schedule`.
- **Interactive HTML Scorecards & Telegram Mini App:** Optional FastAPI Mini App (`MINI_APP_DOMAIN`) with Practice & Exam modes, KaTeX math rendering, and encrypted session payloads.

---

## ⚡ Quick Start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Fill in BOT_TOKEN, MONGODB_URI, OWNER_ID=7889403389, OWNER_ONLY=true

python run.py
```

### Key Environment Variables

| Variable | Description |
|---|---|
| `BOT_TOKEN` | Telegram Bot API token from `@BotFather` |
| `MONGODB_URI` | MongoDB Atlas connection string |
| `OWNER_ID` | Owner Telegram user ID (`7889403389`) |
| `OWNER_ONLY` | `true` to lock bot management to `OWNER_ID` while keeping group voting & participant DM `/mystats` / `/mistakes` enabled |
| `MINI_APP_DOMAIN` | Optional public HTTPS URL for the Telegram Mini App |
| `ENCRYPTION_KEY` | Optional key for encrypting stored AI API keys in MongoDB |

---

## 📜 Credits & Trademark

- **Bot Owner & Creator:** **Mukesh** ([@NotSoErudite](https://t.me/NotSoErudite))™
- Licensed under the [MIT License](LICENSE).
