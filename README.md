# Santa Secret NG

Telegram Secret Santa bot, deployed as a Render Web Service using Telegram webhooks.

## Files
- `bot.py` — Telegram bot + FastAPI webhook endpoint
- `requirements.txt` — Python dependencies
- `render.yaml` — Render Blueprint configuration (Free Web Service)

## Deploy
1. Upload all files from this folder to the root of the GitHub repository, replacing the old versions.
2. In Render choose **New + → Blueprint**, then connect `santa-secret-ng`.
3. Set `BOT_TOKEN` to the token from @BotFather when prompted. Never commit the token to GitHub or send it in chat.
4. Deploy and wait for the service to become Live.
5. Open the service's `onrender.com` URL. It should return `{"status":"ok","service":"Santa Secret NG"}`.
6. Open the Telegram bot and send `/start`.

## Important free-plan limitations
- Render Free Web Services sleep after 15 minutes without inbound traffic and can take about a minute to wake up. A Telegram webhook may therefore be delayed while the service wakes.
- The free service has an ephemeral filesystem. The SQLite database can be lost on restart, redeploy, or spin-down. This build is for initial testing only. Do not use it for a real gift exchange until persistent database storage (for example, an external PostgreSQL provider) is configured.
- Render Free Postgres currently expires after 30 days, so it is not a permanent-storage solution for a long-running game.

If a bot token was ever exposed publicly, revoke it with @BotFather and use a new token.
