"""Muhim yangiliklar taqvimi.

Dollar bo'yicha yuqori ta'sirli xabar atrofida yangi savdo ochilmaydi. Taqvim bepul va
norasmiy manbadan olinadi: u ishlamay qolsa, xabarlar odatda chiqadigan soatlarda to'xtaladi.
"""
from __future__ import annotations

import http.client
import json
import urllib.request
from collections import Counter
from datetime import datetime

from . import VERSION
from .sessions import DAY, NEW_YORK, offsets, usual_news
from .settings import Settings

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
HOUR = 3600
EVERY, RETRY = 6 * HOUR, HOUR  # manba tez-tez so'rashni yoqtirmaydi


def download() -> str:
    request = urllib.request.Request(URL, headers={"User-Agent": f"OltinRobot/{VERSION}"})
    with urllib.request.urlopen(request, timeout=20) as r:
        return r.read(2_000_000).decode("utf-8", "replace")


def _week(t: int) -> int:
    """Hafta raqami. Hafta yakshanbadan, Nyu-York vaqti bilan boshlanadi."""
    return ((t + offsets(t, NEW_YORK)) // DAY + 4) // 7


def _parse(text: str) -> tuple[int, list[dict]]:
    """Taqvim qaysi haftaniki va undagi muhim xabarlar."""
    rows = json.loads(text)
    weeks, events = Counter(), []
    for r in rows if isinstance(rows, list) else []:
        try:
            when = datetime.fromisoformat(r["date"])
            country, impact, title = r["country"], r["impact"], str(r["title"])
        except (KeyError, TypeError, ValueError):
            continue
        if when.tzinfo is None:
            continue
        ts = int(when.timestamp())
        weeks[_week(ts)] += 1
        if country == "USD" and impact == "High":
            events.append({"ts": ts, "title": title[:80]})
    if not weeks:
        raise ValueError("taqvim bo'sh")
    return weeks.most_common(1)[0][0], sorted(events, key=lambda e: e["ts"])


class Calendar:
    def __init__(self, fetch=download, cache: dict | None = None):
        cache = cache or {}
        self._fetch = fetch
        self._week: int | None = cache.get("week")
        self.events: list[dict] = cache.get("events", [])
        self._next = cache.get("next", 0)

    def cache(self) -> dict:
        return {"week": self._week, "events": self.events, "next": self._next}

    def refresh(self, now: int) -> bool:
        """Vaqti kelgan bo'lsa taqvimni yangilaydi. Yangilansa True."""
        if self._next - EVERY <= now < self._next:
            return False
        try:
            self._week, self.events = _parse(self._fetch())
        except (OSError, ValueError, http.client.HTTPException):
            self._next = now + RETRY
            return False
        self._next = now + (EVERY if self.ready(now) else RETRY)
        return True

    def ready(self, now: int) -> bool:
        return self._week == _week(now)

    def listing(self, day: dict) -> list[dict]:
        """Panel uchun: shu savdo kuni va undan keyingi xabarlar. Taqvim bo'lmasa, odatiy vaqtlar."""
        if self.ready(day["to"]):
            return [e for e in self.events if e["ts"] >= day["from"]]
        return [{"ts": t, "title": "Yangiliklar odatda shu vaqtda chiqadi"} for t in usual_news(day["to"])]

    def block(self, now: int, s: Settings) -> str | None:
        if not s.news_filter:
            return None
        near = lambda ts: -s.news_before * 60 <= now - ts <= s.news_after * 60
        if self.ready(now):
            return next((f"muhim yangilik vaqti: {e['title']}" for e in self.events if near(e["ts"])), None)
        if any(near(ts) for ts in usual_news(now)):
            return "yangiliklar taqvimi olinmadi, odatiy yangilik vaqti"
        return None
