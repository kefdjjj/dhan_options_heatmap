
import time
import requests

BASE_URL = "https://api.dhan.co/v2"

class DhanAPIError(RuntimeError):
    pass

class DhanClient:
    def __init__(self, client_id: str, access_token: str, timeout: int = 20):
        self.client_id, self.access_token, self.timeout = client_id.strip(), access_token.strip(), timeout
        self._last_option_request = 0.0
        self.session = requests.Session()
        self.session.headers.update({"access-token": self.access_token, "client-id": self.client_id,
                                     "Content-Type": "application/json", "Accept": "application/json"})

    def _post(self, path, payload, option_chain=False):
        if option_chain:
            elapsed = time.monotonic() - self._last_option_request
            if elapsed < 3.1:
                time.sleep(3.1 - elapsed)
            self._last_option_request = time.monotonic()
        try:
            response = self.session.post(f"{BASE_URL}{path}", json=payload, timeout=self.timeout)
        except requests.RequestException as exc:
            raise DhanAPIError(f"Network error: {exc}") from exc
        try:
            body = response.json()
        except ValueError:
            body = {"raw": response.text}
        if not response.ok:
            message = body.get("errorMessage") or body.get("message") or str(body)
            raise DhanAPIError(f"HTTP {response.status_code}: {message}")
        if isinstance(body, dict) and (body.get("status") == "failure" or body.get("errorCode")):
            raise DhanAPIError(body.get("remarks") or body.get("errorMessage") or str(body))
        return body

    def expiry_list(self, security_id, segment):
        body = self._post("/optionchain/expirylist", {"UnderlyingScrip": int(security_id),
                                                      "UnderlyingSeg": segment})
        data = body.get("data", [])
        if isinstance(data, dict):
            data = data.get("expiryList", data.get("expiries", []))
        return [str(x)[:10] for x in data]

    def option_chain(self, security_id, segment, expiry):
        return self._post("/optionchain", {"UnderlyingScrip": int(security_id),
                                           "UnderlyingSeg": segment, "Expiry": expiry},
                          option_chain=True)
