"""Bounded one-shot snapshot helper for Dhan's official 20-level FullDepth feed."""
import asyncio
import time
import re
import pandas as pd

async def _receive_complete_depth(feed, timeout_seconds):
    deadline = time.monotonic() + timeout_seconds
    bid_packet = None
    ask_packet = None
    while time.monotonic() < deadline:
        remaining = max(0.1, deadline - time.monotonic())
        raw = await asyncio.wait_for(feed.ws.recv(), timeout=remaining)
        packet = raw
        while packet:
            update = feed.process_data(packet)
            if not update:
                break
            packet = update.pop("remaining_data", None)
            if update.get("type") == "Bid":
                bid_packet = update
            elif update.get("type") == "Ask":
                ask_packet = update
            if (bid_packet and ask_packet and
                    bid_packet.get("security_id") == ask_packet.get("security_id")):
                return feed.combine_and_format_depth(bid_packet, ask_packet)
    raise TimeoutError("No complete bid/ask depth pair arrived before timeout.")

def fetch_20_depth(client_id: str, access_token: str, security_id: str, timeout_seconds: int = 10) -> pd.DataFrame:
    try:
        from dhanhq import DhanContext, FullDepth
    except ImportError as exc:
        raise RuntimeError("Install the current DhanHQ Python SDK: pip install -U dhanhq") from exc

    context = DhanContext(client_id, access_token)
    feed = FullDepth(context, [(FullDepth.NSE_FNO, str(security_id))], depth_level=20)
    try:
        feed.run_forever()
        combined = feed.loop.run_until_complete(
            _receive_complete_depth(feed, max(2, int(timeout_seconds)))
        )
        return _parse_sdk_lines(combined.get("depth", []))
    except asyncio.TimeoutError as exc:
        raise TimeoutError(
            f"No complete depth packet arrived within {timeout_seconds}s. "
            "Check market hours, contract security ID and Dhan Data API depth entitlement."
        ) from exc
    finally:
        try:
            feed.close_connection()
        except Exception:
            pass

def _parse_sdk_lines(lines):
    rows = []
    pattern = re.compile(
        r"bid\\s*:\\s*\\{price:([\\d.]+),\\s*quantity:(\\d+),\\s*no_of_orders:(\\d+)\\}"
        r"\\s*\\|\\s*ask\\s*:\\s*\\{price:([\\d.]+),\\s*quantity:(\\d+),\\s*no_of_orders:(\\d+)\\}",
        re.IGNORECASE
    )
    for level, line in enumerate(lines, start=1):
        match = pattern.search(str(line))
        if not match:
            continue
        bp, bq, bo, ap, aq, ao = match.groups()
        rows.append({
            "Level": level, "Bid Price": float(bp), "Bid Quantity": int(bq),
            "Bid Orders": int(bo), "Ask Price": float(ap), "Ask Quantity": int(aq),
            "Ask Orders": int(ao), "Spread": round(float(ap) - float(bp), 2)
        })
    return pd.DataFrame(rows, columns=[
        "Level", "Bid Price", "Bid Quantity", "Bid Orders",
        "Ask Price", "Ask Quantity", "Ask Orders", "Spread"
    ])
