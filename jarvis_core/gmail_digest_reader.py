"""Read a 24-hour Gmail search in a temporary, unfocused browser target."""

import asyncio
import json
from urllib.parse import quote, urlparse


class CDP:
    def __init__(self, socket):
        self.socket = socket
        self.sequence = 0

    async def call(self, method, params=None, session=None):
        self.sequence += 1
        command = {"id": self.sequence, "method": method, "params": params or {}}
        if session:
            command["sessionId"] = session
        await self.socket.send_json(command)
        async with asyncio.timeout(45):
            while True:
                message = await self.socket.receive_json()
                if message.get("id") != self.sequence:
                    continue
                if "error" in message:
                    raise RuntimeError("Không đọc được tab tổng kết Gmail.")
                return message.get("result", {})


def search_query(start, end):
    # Gmail accepts Unix seconds, avoiding Gmail's date-string timezone rules.
    return f"after:{int(start.timestamp())} before:{int(end.timestamp())} -in:spam -in:trash -from:me"


async def read_day(host, start, end, *, max_rows=500):
    import aiohttp

    account = host.configured_gmail_account()
    if not account:
        return {"ok": False, "reason": "no_account", "messages": []}
    # Background startup can never promote a browser to visible mode.
    if not await asyncio.to_thread(host.ensure_jarvis_chrome, host.configured_gmail_url(), background=True):
        return {"ok": False, "reason": "browser_unavailable", "messages": []}
    owner = host._jarvis_debug_port_owner_pid()
    if owner is None or not host._process_has_jarvis_chrome_args(owner):
        return {"ok": False, "reason": "browser_unverified", "messages": []}
    def owned():
        return (host._jarvis_debug_port_owner_pid() == owner
                and host._process_has_jarvis_chrome_args(owner))

    target = None
    result = {"ok": False, "reason": "unavailable", "messages": []}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as http:
        async with http.get(host.JARVIS_CHROME_DEBUG_URL + "/json/version") as response:
            info = await response.json()
        ws_url = info.get("webSocketDebuggerUrl", "")
        parsed = urlparse(ws_url)
        if (parsed.scheme != "ws" or parsed.hostname != "127.0.0.1"
                or parsed.port != host.JARVIS_CHROME_DEBUG_PORT or not owned()):
            return {"ok": False, "reason": "browser_unverified", "messages": []}
        async with http.ws_connect(ws_url, max_msg_size=4 * 1024 * 1024) as socket:
            cdp = CDP(socket)
            try:
                created = await cdp.call("Target.createTarget", {"url": "about:blank", "background": True})
                target = created["targetId"]
                host.mcp_page_topology_changed = True
                attached = await cdp.call("Target.attachToTarget", {"targetId": target, "flatten": True})
                session = attached["sessionId"]
                query = search_query(start, end)
                url = host.configured_gmail_url().split("#", 1)[0] + "#search/" + quote(query, safe="")
                await cdp.call("Page.navigate", {"url": url}, session)

                script = """(() => {
                    const data = (%s)();
                    const text = (document.querySelector('[role=main]')?.innerText || '')
                        .normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase();
                    return {...data, accountOk: document.title.toLowerCase().includes(%s),
                        searchOk: location.hash.startsWith('#search/'),
                        empty: /no conversations found|no results|khong co (?:thu|cuoc tro chuyen|ket qua)/.test(text)};
                })()""" % (host.GMAIL_INBOX_SCRIPT, json.dumps(account))
                next_script = r"""(() => {
                    const nodes = [...document.querySelectorAll('[role=button],button')];
                    const next = nodes.find(node => {
                        const label = (node.getAttribute('aria-label') || node.getAttribute('data-tooltip') || '').trim();
                        return /^(Older|Cũ hơn)$/i.test(label) && node.getClientRects().length > 0;
                    });
                    if (!next || next.getAttribute('aria-disabled') === 'true' || next.disabled) return false;
                    next.click(); return true;
                })()"""

                async def evaluate(expression):
                    if not owned():
                        raise RuntimeError("Chrome đã thay đổi trong khi đọc tổng kết.")
                    response = await cdp.call("Runtime.evaluate", {
                        "expression": expression, "returnByValue": True, "awaitPromise": True,
                    }, session)
                    if response.get("exceptionDetails"):
                        raise RuntimeError("Không trích xuất được danh sách Gmail.")
                    return response.get("result", {}).get("value")

                messages = []
                seen = set()
                previous_ids = None
                for _page in range(50):
                    data = None
                    for _attempt in range(45):
                        data = await evaluate(script)
                        if isinstance(data, dict) and data.get("loginRequired"):
                            return {"ok": False, "reason": "login", "messages": []}
                        if isinstance(data, dict) and data.get("accountOk") and data.get("searchOk"):
                            rows = data.get("messages", [])
                            ids = tuple(str(row.get("id")) for row in rows)
                            if (rows and ids != previous_ids) or (data.get("empty") and not messages):
                                break
                        await asyncio.sleep(1)
                    else:
                        return {"ok": False, "reason": "search_not_ready", "messages": []}
                    rows = data.get("messages", [])
                    previous_ids = tuple(str(row.get("id")) for row in rows)
                    for row in rows:
                        if not isinstance(row, dict) or not row.get("id") or row["id"] in seen:
                            continue
                        seen.add(row["id"])
                        clean = {key: str(row.get(key, ""))[:limit] for key, limit in
                                 (("id", 128), ("sender", 200), ("email", 200),
                                  ("subject", 300), ("snippet", 300), ("time", 120))}
                        clean["unread"] = bool(row.get("unread"))
                        messages.append(clean)
                    if data.get("empty"):
                        result = {"ok": True, "messages": messages, "truncated": False}
                        break
                    has_next = await evaluate(next_script)
                    if not has_next or len(messages) >= max_rows:
                        result = {"ok": True, "messages": messages[:max_rows],
                                  "truncated": bool(has_next or len(messages) > max_rows)}
                        break
                else:
                    result = {"ok": True, "messages": messages[:max_rows], "truncated": True}
            finally:
                if target and owned():
                    await cdp.call("Target.closeTarget", {"targetId": target})
                    host.mcp_page_topology_changed = True
    return result
