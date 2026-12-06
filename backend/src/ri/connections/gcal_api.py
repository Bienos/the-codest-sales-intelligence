"""A person's own Google Calendar, read-only, for the daily brief's "In your calendar today".

It reuses the Gmail client's careful plumbing (token refresh, pacing, retries, quiet logging; connections/gmail_api.py) with ONE extra
read: `events.list` on the primary calendar for a time window. The scope is `calendar.events.readonly`: it can see events, never change,
create or delete one, and never sees other calendars' settings.

Nothing from the calendar is stored. Events are read when the brief is put together and dropped afterwards; only the connection (the
sealed refresh token) is kept, in user_connections like Gmail's."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx

from .gmail_api import GmailClient, GmailConfigError, GmailError, GmailUnavailable, _reason

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
SCOPES = ("openid", "email", CALENDAR_SCOPE)         # exactly this: nothing that writes to the calendar
API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
MAX_EVENTS = 50


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime | None            # None for an all-day event (then `day` is set)
    end: datetime | None
    day: date | None
    attendees: tuple[str, ...]        # other people's addresses (yours and rooms are left out), lower case
    link: str | None                  # the event in Google Calendar
    video: str | None                 # Meet / Zoom / Teams link when the event has one


def _when(v: Any) -> tuple[datetime | None, date | None]:
    if not isinstance(v, dict):
        return None, None
    if isinstance(v.get("dateTime"), str):
        try:
            t = datetime.fromisoformat(v["dateTime"].replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)), None
        except ValueError:
            return None, None
    if isinstance(v.get("date"), str):
        try:
            return None, date.fromisoformat(v["date"])
        except ValueError:
            return None, None
    return None, None


def _https(url: Any) -> str | None:
    if not isinstance(url, str):
        return None
    try:
        return url if urlsplit(url).scheme == "https" else None
    except ValueError:
        return None


def parse_event(e: dict[str, Any]) -> Event | None:
    """One Calendar API event, or None for one to leave out: cancelled, declined by you, a free "working location" or "out of office" block."""
    if not isinstance(e, dict) or not isinstance(e.get("id"), str) or e.get("status") == "cancelled":
        return None
    if e.get("eventType") in ("workingLocation", "outOfOffice", "focusTime"):
        return None
    people = [a for a in e.get("attendees") or [] if isinstance(a, dict)]
    if any(a.get("self") and a.get("responseStatus") == "declined" for a in people):
        return None
    start, day = _when(e.get("start"))
    end, _ = _when(e.get("end"))
    if start is None and day is None:
        return None
    others = tuple(dict.fromkeys(str(a["email"]).strip().lower() for a in people
                                 if isinstance(a.get("email"), str) and "@" in a["email"] and not a.get("self") and not a.get("resource")))
    video = _https(e.get("hangoutLink"))
    if not video:
        for ep in ((e.get("conferenceData") or {}).get("entryPoints") or []):
            if isinstance(ep, dict) and ep.get("entryPointType") == "video":
                video = _https(ep.get("uri"))
                break
    title = " ".join(str(e.get("summary") or "").split())[:200] or "(no title)"
    return Event(id=e["id"], title=title, start=start, end=end, day=day, attendees=others, link=_https(e.get("htmlLink")), video=video)


class CalendarClient(GmailClient):
    """One person's primary calendar, read-only. Use as a context manager."""

    def __repr__(self) -> str:
        return "CalendarClient(<hidden>)"

    def events(self, start: datetime, end: datetime) -> list[Event]:
        """Events that overlap [start, end), in start order, recurring events expanded. At most MAX_EVENTS."""
        params = {"timeMin": start.astimezone(timezone.utc).isoformat(), "timeMax": end.astimezone(timezone.utc).isoformat(), "singleEvents": "true",
                  "orderBy": "startTime", "maxResults": MAX_EVENTS,
                  "fields": "items(id,status,eventType,summary,start,end,attendees(email,self,resource,responseStatus),htmlLink,hangoutLink,conferenceData/entryPoints)"}
        r: httpx.Response = self._send("GET", API, params=params)
        if r.status_code != 200:
            reason = _reason(r)
            if r.status_code == 403 and reason in ("accessNotConfigured", "SERVICE_DISABLED"):
                raise GmailConfigError("The Google Calendar API is not switched on for the company's Google project. An administrator needs to switch it on.", reason)
            if r.status_code in (401, 403):
                raise GmailConfigError("Google did not allow reading this calendar. Connect Google Calendar again and allow read access.", reason)
            raise GmailError(f"Google did not accept the request ({r.status_code}).", reason, r.status_code)
        try:
            items = r.json().get("items") or []
        except (ValueError, AttributeError):
            raise GmailUnavailable("Google sent an answer we could not read.") from None
        out = [ev for ev in (parse_event(x) for x in items) if ev]
        return out[:MAX_EVENTS]
