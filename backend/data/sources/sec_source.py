"""SEC EDGAR companyfacts：美股财报（research.md R1）。

返回 SEC 的原始字节，原样保存；解析在 fundamentals.py 中完成。
SEC 要求请求带写明联系方式的 User-Agent，每秒不超过 10 次。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
MIN_INTERVAL = 0.15  # 秒；比 SEC 的每秒 10 次再慢一点
TIMEOUT = 60


class SecError(RuntimeError):
    pass


def _urlopen(req: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


class SecSource:
    name = "sec"
    _lock = threading.Lock()
    _last = 0.0

    def __init__(
        self, user_agent: str, opener: Callable[[urllib.request.Request], bytes] = _urlopen
    ):
        self.user_agent = user_agent
        self.opener = opener

    def _wait(self) -> None:
        with SecSource._lock:
            gap = time.monotonic() - SecSource._last
            if gap < MIN_INTERVAL:
                time.sleep(MIN_INTERVAL - gap)
            SecSource._last = time.monotonic()

    def companyfacts(self, cik: str) -> bytes:
        url = URL.format(cik=cik)
        req = urllib.request.Request(
            url, headers={"User-Agent": self.user_agent, "Accept": "application/json"}
        )
        self._wait()
        try:
            data = self.opener(req)
        except urllib.error.HTTPError as e:
            raise SecError(f"SEC 返回 {e.code}（{url}）") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise SecError(f"无法访问 SEC：{reason}") from e
        try:
            parsed = json.loads(data)
        except ValueError as e:
            raise SecError(f"SEC 返回的不是 JSON（{url}）") from e
        if not isinstance(parsed, dict) or "facts" not in parsed:
            raise SecError(f"SEC 返回的内容里没有财报数据（{url}）")
        return data
