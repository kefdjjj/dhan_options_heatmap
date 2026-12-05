"""Bounded one-shot snapshot helper for Dhan's official 20-level FullDepth feed."""
import asyncio
import re
import pandas as pd

def fetch_20_depth(client_id: str, access_token: str, security_id: str, timeout_seconds: int = 10) -> pd.DataFrame:
    try:
        from dhanhq import DhanContext, FullDepth
    except ImportError as exc:
        raise RuntimeError("FullDepth requires the current DhanHQ Python SDK. Run: pip install -U dhanhq") from exc

    context = DhanContext(client_id, access_token)
    feed = FullDepth(context, [(FullDepth.NSE_FNO, str(security_id))], depth_level=20)
    try:
        feed.run_forever()
        # SDK get_data() blocks indefinitely. Use its own event loop with a timeout,
        # then pass the received binary packet through the SDK's official parser.
        raw = feed.loop.run_until_complete(
            asyncio.wait_for(feed.ws.recv(), timeout=max(2, int(timeout_seconds)))
        )
        remaining = raw
        bid_packet = ask_packet = None
        while remaining:
            update = feed.process_data(remaining)
            if not update:
                break
            remaining = update.pop("remaining_data", None)
            if update.get("type") == "Bid":
                bid_packet = update
            elif update.get("type") == "Ask":
                ask_packet = update
            if (bid_packet and ask_packet and
                    bid_packet.get("security_id") == ask_packet.get("security_id")):
                combined = feed.combine_and_format_depth(bid_packet, ask_packet)
                return _parse_sdk_lines(combined.get("depth", []))
        return pd.DataFrame(columns=["Level", "Bid Price", "Bid Quantity", "Bid Orders",
                                     "Ask Price", "Ask Quantity", "Ask Orders"])
    except asyncio.TimeoutError as exc:
        raise TimeoutError(
            f"No complete depth packet arrived within {timeout_seconds}s. "
            "Check market hours, the contract security ID and Dhan Data API depth entitlement."
        ) from exc
    finally:
        try:
            feed.close_connection()
        except Exception:
            pass

def _parse_sdk_lines(lines):
    rows = []
    pattern = re.compile(
        r"bid\s*:\s*\{price:([\d.]+),\s*quantity:(\d+),\s*no_of_orders:(\d+)\}"
        r"\s*\|\s*ask\s*:\s*\{price:([\d.]+),\s*quantity:(\d+),\s*no_of_orders:(\d+)\}",
        re.IGNORECASE
    )
    for level, line in enumerate(lines, start=1):
        match = pattern.search(str(line))
        if not match:
            continue
        bid_price, bid_qty, bid_orders, ask_price, ask_qty, ask_orders = match.groups()
        rows.append({
            "Level": level,
            "Bid Price": float(bid_price),
            "Bid Quantity": int(bid_qty),
            "Bid Orders": int(bid_orders),
            "Ask Price": float(ask_price),
            "Ask Quantity": int(ask_qty),
            "Ask Orders": int(ask_orders),
            "Spread": round(float(ask_price) - float(bid_price), 2)
        })
    return pd.DataFrame(rows)
