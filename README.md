# Santa Secret NG

Telegram Secret Santa bot for Render.

## Files
- `bot.py` — bot code
- `requirements.txt` — Python dependencies
- `render.yaml` — Render background worker blueprint

## Deploy
1. Upload these files to your GitHub repository (extract this ZIP first).
2. In Render choose **New + → Blueprint**, connect the repository.
3. When prompted, set `BOT_TOKEN` to a NEW token from @BotFather.
4. Deploy the worker.

Important: do not commit your bot token to GitHub. If a token was exposed, revoke it with @BotFather and use the replacement.

The bot uses SQLite in its working directory. For durable production storage, configure persistent storage or migrate to a managed PostgreSQL database before relying on long-term records.
