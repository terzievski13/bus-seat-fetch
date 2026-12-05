# bus-seat-fetch

Watches free seats on the Union Ivkoni bus Габрово → София, 06.12.2026, 08:15,
and sends a Telegram message every time the count reaches a new multiple of 5.

## How it works
- `.github/workflows/watch.yml` – GitHub wakes the script every 5 minutes.
- `watcher.py` – checks every 15 min (every 5 min once seats drop below 10),
  downloads the results page, reads "XX свободни места" for the 08:15 departure,
  and messages you on Telegram.
- `config.json` – route URL, departure time and thresholds. Edit this to watch another bus.
- `state.json` – created automatically; remembers the last count and check time.
- `detective/` – the one-time script that found the city IDs (Габрово = 38, София = 161)
  and showed the seat count is in the page HTML itself (no hidden API).

## Setup
Repository Settings → Secrets and variables → Actions → New repository secret:
`TELEGRAM_BOT_TOKEN` = the token from @BotFather. Send your bot any message first.
Then Actions → "Watch bus seats" → Run workflow.
