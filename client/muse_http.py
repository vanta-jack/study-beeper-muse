"""muse.ai HTTP side: cookie session -> VM discovery -> wake -> gateway token.

Secrets (cookies, tokens) are read from a local file and never printed.
"""
import json, re, uuid, urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
BROWSER_HEADERS = {
    "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9", "sec-ch-ua": '"Not:A-Brand";v="8", "Chromium";v="156"',
    "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Linux"', "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors", "sec-fetch-site": "same-origin",
}
BASE = "https://muse.ai"


class MuseHTTP:
    def __init__(self, cookies):
        self.cookie = "; ".join(f"{c['name']}={c['value']}" for c in cookies if c["domain"].lstrip(".").endswith("muse.ai"))

    @classmethod
    def from_file(cls, path):
        return cls(json.load(open(path)))

    def _req(self, method, path, body=None):
        h = {**BROWSER_HEADERS, "Cookie": self.cookie, "User-Agent": UA, "Origin": BASE, "Referer": BASE + "/"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        r = urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=h, method=method), timeout=20)
        return r.status, r.read().decode("utf-8", "replace")

    def auth_check(self):
        st, b = self._req("POST", "/api/auth/check")
        j = json.loads(b)
        return {"status": st, "ok": j.get("ok"), "outcome": j.get("outcome")}

    def discover_vm(self):
        """Parse the SSR payload of muse.ai/ for the default VM and its gateway URL."""
        _, html = self._req("GET", "/")
        html = html.replace('\\"', '"')
        vm = re.search(r'"vms":\[\{"vmId":"([0-9a-f-]{36})","vmName":"([0-9a-f-]{36})","gatewayUrl":"(wss://[^"]+)"', html)
        if not vm:
            raise RuntimeError("could not find VM inventory in muse.ai SSR payload")
        return {"vm_id": vm.group(1), "vm_name": vm.group(2), "gateway_url": vm.group(3)}

    def wake(self, vm_id):
        st, b = self._req("POST", "/api/hatch/vm/wake", {
            "vm_id": vm_id, "retry_count": 0, "connect_attempt_id": str(uuid.uuid4()),
            "wake_trigger": "mount", "open_id": str(uuid.uuid4()), "away_ms": 0})
        return st, json.loads(b).get("status")

    def gateway_token(self, gateway_url, vm_name):
        st, b = self._req("POST", "/api/hatch/token", {"vmAddress": gateway_url, "vmName": vm_name})
        j = json.loads(b)
        return j["token"], j.get("notary_token")
