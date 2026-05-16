"""Phase 0 gate: verify HMAC signing + IP whitelist against Binance Futures Testnet."""
import hashlib
import hmac
import os
import time
import urllib.parse

import httpx
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.environ["BINANCE_API_KEY"]
SECRET = os.environ["BINANCE_SECRET_KEY"].encode()
BASE = "https://testnet.binancefuture.com"


def sign(params: dict) -> str:
    qs = urllib.parse.urlencode(params)
    return hmac.new(SECRET, qs.encode(), hashlib.sha256).hexdigest()


def main() -> None:
    with httpx.Client(timeout=10.0) as client:
        server_time = client.get(f"{BASE}/fapi/v1/time").json()["serverTime"]
        params = {"timestamp": server_time, "recvWindow": 5000}
        params["signature"] = sign(params)
        r = client.get(
            f"{BASE}/fapi/v2/balance",
            params=params,
            headers={"X-MBX-APIKEY": API_KEY},
        )

    print(f"HTTP {r.status_code}")
    if r.status_code != 200:
        print(f"body: {r.text}")
        raise SystemExit(1)

    balances = r.json()
    nonzero = [b for b in balances if float(b["balance"]) > 0]
    print(f"assets returned: {len(balances)} | nonzero: {len(nonzero)}")
    for b in nonzero[:5]:
        print(f"  {b['asset']:6} balance={b['balance']:>18} available={b['availableBalance']}")
    used = r.headers.get("X-MBX-USED-WEIGHT-1M", "?")
    print(f"X-MBX-USED-WEIGHT-1M: {used}")
    print("OK")


if __name__ == "__main__":
    main()
