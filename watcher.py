"""
Bus seat watcher.

GitHub runs this every 5 minutes. Each run it:
  1. reads state.json (what we saw last time, and when),
  2. decides whether it's time to check (every 15 min, or every 5 when < 10 seats),
  3. downloads the results page and finds the seat count for our departure,
  4. sends a Telegram message if the count reached a new multiple of 5,
  5. saves the new state so the next run remembers.

It only uses Python's built-in libraries, so nothing needs installing.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
STATE_FILE = HERE / "state.json"
TZ = ZoneInfo("Europe/Sofia")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip().strip('"')  # strip stray spaces/quotes from pasting


# ---------- small helpers ----------

def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def telegram(method, params):
    """Call the Telegram Bot API (a normal web address) and return its JSON answer."""
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(url, data=data, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        hint = {401: "the token is wrong - copy it again from @BotFather",
                400: "Telegram can't find the chat - send your bot a message first",
                403: "the bot is blocked - open the bot in Telegram and press Start"}.get(e.code, "")
        raise SystemExit(f"TELEGRAM ERROR {e.code}: {body}\n-> {hint}")


def find_chat_id(state):
    """Use the saved/secret chat ID, or find it from the last message sent to the bot."""
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or state.get("chat_id")
    if chat_id:
        return chat_id
    me = telegram("getMe", {}).get("result", {})
    updates = telegram("getUpdates", {}).get("result", [])
    print(f"Bot: @{me.get('username')} - messages waiting: {len(updates)}")
    for u in reversed(updates):
        msg = u.get("message") or u.get("my_chat_member") or {}
        if "chat" in msg:
            state["chat_id"] = msg["chat"]["id"]
            return state["chat_id"]
    return None


def notify(state, text):
    print("NOTIFY:", text)
    if not TOKEN:
        print("No TELEGRAM_BOT_TOKEN secret set - skipping the message.")
        return False
    chat_id = find_chat_id(state)
    if not chat_id:
        print("No chat found. Send any message to your bot in Telegram first.")
        return False
    telegram("sendMessage", {"chat_id": chat_id, "text": text})
    return True


# ---------- reading the page ----------

def fetch_seats():
    """Download the page and return the free seats for our departure (0 if sold out)."""
    req = urllib.request.Request(CONFIG["url"], headers={"User-Agent": "Mozilla/5.0 (seat watcher)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", errors="replace")
    return parse_seats(html, CONFIG["departure_time"])


def parse_seats(html, departure_time):
    # Each departure on the page is a block starting with "tickets-results-item".
    blocks = html.split("tickets-results-item ")[1:]
    for block in blocks:
        # The first time in the block is the departure time.
        times = re.findall(r'result-item-time">\s*(\d{1,2}:\d{2})', block)
        if not times or times[0] != departure_time:
            continue
        m = re.search(r"(\d+)\s*свободни места", block)
        if m:
            return int(m.group(1))
        if "няма свободни места" in block:
            return 0
    return None  # departure not found - the page may have changed


# ---------- the decision logic ----------

def crossed_multiple(old, new, step):
    """True if the count went down and reached a multiple of `step` it wasn't at before.
    Example (step 5): 21 -> 20 yes, 21 -> 18 yes (passed 20), 23 -> 21 no, 20 -> 18 no."""
    if old is None or new >= old:
        return False
    next_multiple_at_or_above_new = -(-new // step) * step  # rounds new UP to a multiple of step
    return next_multiple_at_or_above_new < old


def main():
    now = datetime.now(TZ)
    departure = datetime.fromisoformat(CONFIG["departure_datetime"]).replace(tzinfo=TZ)
    if now >= departure:
        print("The bus has already left - nothing to do. You can disable the workflow.")
        return 3  # special exit code: tells the loop to stop for good

    state = load_state()
    last_seats = state.get("last_seats")
    last_check = state.get("last_check")
    force = os.environ.get("FORCE_CHECK") == "1"

    # Should we check this time?
    if last_check and not force:
        minutes_since = (now - datetime.fromisoformat(last_check)).total_seconds() / 60
        fast_mode = last_seats is not None and last_seats < CONFIG["fast_below"]
        if not fast_mode and minutes_since < CONFIG["slow_minutes"] - 1:
            print(f"Last check {minutes_since:.0f} min ago, {last_seats} seats - skipping this run.")
            return

    try:
        seats = fetch_seats()
    except Exception as e:
        print("Could not load the page:", e)
        return  # try again next run; a temporary site hiccup shouldn't spam you

    print(f"{now:%H:%M} - free seats: {seats}")
    state["last_check"] = now.isoformat()

    if seats is None:
        if not state.get("warned_missing"):
            notify(state, "⚠️ Bus watcher: I couldn't find the 08:15 departure on the page. "
                          "The site may have changed.\n" + CONFIG["url"])
            state["warned_missing"] = True
        save_state(state)
        return
    state["warned_missing"] = False

    if last_seats is None:
        sent = notify(state, f"✅ Bus watcher started.\nГаброво → София, 06.12 at 08:15\n"
                      f"Free seats right now: {seats}\n"
                      f"I'll message you at every multiple of 5 (20, 15, 10, 5, 0).")
        if not sent:
            print("Telegram isn't set up yet - not saving, so the start message is sent once it is.")
            return
    elif crossed_multiple(last_seats, seats, CONFIG["notify_every"]):
        extra = " Checking every 5 minutes now." if seats < CONFIG["fast_below"] <= last_seats else ""
        sold_out = " SOLD OUT." if seats == 0 else ""
        notify(state, f"🚌 Seats dropped: {last_seats} → {seats}.{sold_out}{extra}\n{CONFIG['url']}")

    state["last_seats"] = seats
    save_state(state)


if __name__ == "__main__":
    sys.exit(main())
