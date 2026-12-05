
"""
Optional Dhan WebSocket worker for underlying index LTP.
Run in a separate terminal on a machine that stays online.
Option-chain OI/Greeks remain REST snapshots; this worker streams the underlying index quote.
"""
import os
import time
from dotenv import load_dotenv
from dhanhq import DhanContext, MarketFeed
from oi_store import save_live_tick

load_dotenv()
CLIENT_ID = os.getenv("DHAN_CLIENT_ID", "")
ACCESS_TOKEN = os.getenv("DHAN_ACCESS_TOKEN", "")

# Dhan IDX exchange segment (0) with ticker packets.
# Confirm the IDs against the current Dhan instrument master for your account.
INSTRUMENTS = [
    (MarketFeed.IDX, "13", MarketFeed.Ticker),  # NIFTY
    (MarketFeed.IDX, "25", MarketFeed.Ticker),  # BANKNIFTY
    (MarketFeed.IDX, "51", MarketFeed.Ticker),  # SENSEX
]

def on_message(feed, message):
    if isinstance(message, list):
        for item in message:
            on_message(feed, item)
        return
    if not isinstance(message, dict):
        return
    security_id = message.get("security_id") or message.get("securityId")
    ltp = message.get("LTP") or message.get("ltp") or message.get("last_price")
    segment = message.get("exchange_segment") or message.get("exchangeSegment") or "IDX_I"
    if security_id and ltp is not None:
        save_live_tick(security_id, segment, ltp, message)

def on_error(feed, error):
    print(f"[Dhan WebSocket] {error}")

if __name__ == "__main__":
    if not CLIENT_ID or not ACCESS_TOKEN:
        raise SystemExit("Set DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in .env before starting.")
    ctx = DhanContext(CLIENT_ID, ACCESS_TOKEN)
    feed = MarketFeed(ctx, INSTRUMENTS, version="v2", on_message=on_message, on_error=on_error)
    print("Starting Dhan index WebSocket worker. Press Ctrl+C to stop.")
    try:
        feed.run()
    except KeyboardInterrupt:
        feed.close_connection()
