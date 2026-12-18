#!/usr/bin/env python3
"""Never miss the next meeting: countdown + one-click join link, from an .ics file.

Reads a calendar export (.ics), finds the meeting that matters right now —
the one in progress, or the next one starting — extracts its video-call join
link (Zoom, Google Meet, Teams, Webex, Slack Huddle, FaceTime, Jitsi, Whereby,
Discord, GoTo, BlueJeans, Chime, RingCentral, 8x8, Zoho, Nextcloud Talk),
and reports the phase: `later`, `alarm` (inside the lead window), `live`
(with progress), or `none`. Snooze targets (until start, +3, +5 minutes) are
computed for alarm UIs and scripts.

Zero dependencies, no account, no server: your calendar never leaves the
machine. Recurrence support is deliberately small: FREQ=DAILY/WEEKLY with
INTERVAL, COUNT and UNTIL.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PLATFORMS = [
    ("Zoom", r"(?:[\w-]+\.)?zoom\.us/(?:j|my|s)/[^\s\"'<>]+"),
    ("Google Meet", r"meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}[^\s\"'<>]*"),
    ("Microsoft Teams", r"teams\.microsoft\.com/l/meetup-join/[^\s\"'<>]+"),
    ("Webex", r"(?:[\w-]+\.)?webex\.com/(?:meet|join)/[^\s\"'<>]+"),
    ("Slack Huddle", r"app\.slack\.com/huddle/[^\s\"'<>]+"),
    ("FaceTime", r"facetime\.apple\.com/join[^\s\"'<>]*"),
    ("Jitsi", r"meet\.jit\.si/[^\s\"'<>]+"),
    ("Whereby", r"whereby\.com/[^\s\"'<>]+"),
    ("Discord", r"discord\.com/channels/[^\s\"'<>]+"),
    ("GoTo Meeting", r"global\.gotomeeting\.com/join/[^\s\"'<>]+"),
    ("BlueJeans", r"(?:[\w-]+\.)?bluejeans\.com/[^\s\"'<>]+"),
    ("Amazon Chime", r"chime\.aws/[^\s\"'<>]+"),
    ("RingCentral", r"v\.ringcentral\.com/join/[^\s\"'<>]+"),
    ("8x8 Meet", r"8x8\.vc/[^\s\"'<>]+"),
    ("Zoho Meeting", r"meet\.zoho\.com/[^\s\"'<>]+"),
    ("Nextcloud Talk", r"[\w.-]+/call/[a-z0-9]+"),
]
_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def find_meeting_link(*texts):
    """Return (platform, url) for the first recognised join link, else (None, None)."""
    blob = "\n".join(t for t in texts if t)
    for url in _URL_RE.findall(blob):
        url = url.rstrip(").,;")
        for platform, pattern in PLATFORMS:
            if re.search(pattern, url, re.IGNORECASE):
                return platform, url
    return None, None


def _unescape(value):
    return (
        value.replace("\\n", "\n").replace("\\N", "\n")
        .replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
    )


def parse_ics(text):
    """Parse VEVENTs into dicts with raw property values and params."""
    lines = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:  # folded line
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw.rstrip())
    events, current = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            events.append(current)
            current = None
        elif current is not None and ":" in line:
            name_params, value = line.split(":", 1)
            parts = name_params.split(";")
            params = {}
            for part in parts[1:]:
                if "=" in part:
                    key, val = part.split("=", 1)
                    params[key.upper()] = val.strip('"')
            current[parts[0].upper()] = (value, params)
    return events


def parse_datetime(value, params, default_tz):
    """ICS datetime -> aware datetime. All-day dates return None (not meetings)."""
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        return None
    match = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", value)
    if not match:
        raise ValueError(f"unsupported datetime: {value!r}")
    naive = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S")
    if match.group(3) == "Z":
        return naive.replace(tzinfo=timezone.utc)
    tzid = params.get("TZID")
    if tzid:
        try:
            return naive.replace(tzinfo=ZoneInfo(tzid))
        except ZoneInfoNotFoundError:
            raise ValueError(f"unknown TZID: {tzid}")
    return naive.replace(tzinfo=default_tz)


def parse_duration(value):
    match = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", value.strip())
    if not match:
        raise ValueError(f"unsupported duration: {value!r}")
    weeks, days, hours, minutes, seconds = (int(g or 0) for g in match.groups())
    return timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)


def expand_event(event, window_start, window_end, default_tz):
    """Yield (start, end) occurrences of one VEVENT inside the window."""
    if "DTSTART" not in event:
        return
    if event.get("STATUS", ("", {}))[0].strip().upper() == "CANCELLED":
        return
    start = parse_datetime(*event["DTSTART"], default_tz)
    if start is None:
        return
    if "DTEND" in event:
        end = parse_datetime(*event["DTEND"], default_tz) or start
    elif "DURATION" in event:
        end = start + parse_duration(event["DURATION"][0])
    else:
        end = start + timedelta(hours=1)
    length = end - start

    rrule = event.get("RRULE", ("", {}))[0]
    if not rrule:
        if window_start <= end and start <= window_end:
            yield start, end
        return
    rules = dict(part.split("=", 1) for part in rrule.split(";") if "=" in part)
    freq = rules.get("FREQ", "").upper()
    if freq not in ("DAILY", "WEEKLY"):
        raise ValueError(f"unsupported RRULE FREQ: {freq or rrule}")
    step = timedelta(days=int(rules.get("INTERVAL", 1)) * (1 if freq == "DAILY" else 7))
    count = int(rules["COUNT"]) if "COUNT" in rules else None
    until = None
    if "UNTIL" in rules:
        raw = rules["UNTIL"]
        until = parse_datetime(raw, {}, timezone.utc) if "T" in raw else datetime.strptime(raw, "%Y%m%d").replace(tzinfo=timezone.utc)
    occurrence, made = start, 0
    while occurrence <= window_end and (count is None or made < count):
        if until is not None and occurrence > until:
            break
        if window_start <= occurrence + length:
            yield occurrence, occurrence + length
        occurrence += step
        made += 1
        if made > 1000:
            break


def meetings_at(events, now, lead_minutes=5, default_tz=timezone.utc):
    """Classify the relevant meeting at `now`."""
    window_start = now - timedelta(days=1)
    window_end = now + timedelta(days=14)
    occurrences = []
    for event in events:
        for start, end in expand_event(event, window_start, window_end, default_tz):
            platform, link = find_meeting_link(
                event.get("URL", ("", {}))[0],
                _unescape(event.get("LOCATION", ("", {}))[0]),
                _unescape(event.get("DESCRIPTION", ("", {}))[0]),
            )
            occurrences.append({
                "title": _unescape(event.get("SUMMARY", ("(untitled)", {}))[0]),
                "start": start, "end": end,
                "platform": platform, "join_url": link,
            })
    occurrences.sort(key=lambda m: m["start"])
    live = [m for m in occurrences if m["start"] <= now < m["end"]]
    upcoming = [m for m in occurrences if m["start"] > now]
    chosen = live[-1] if live else (upcoming[0] if upcoming else None)
    if chosen is None:
        return {"phase": "none", "meeting": None}
    seconds_until = (chosen["start"] - now).total_seconds()
    if live:
        total = (chosen["end"] - chosen["start"]).total_seconds()
        phase = "live"
        progress = round((now - chosen["start"]).total_seconds() / total * 100, 1) if total else 100.0
    else:
        phase = "alarm" if seconds_until <= lead_minutes * 60 else "later"
        progress = None
    result = {
        "phase": phase,
        "meeting": {
            "title": chosen["title"],
            "start": chosen["start"].isoformat(),
            "end": chosen["end"].isoformat(),
            "platform": chosen["platform"],
            "join_url": chosen["join_url"],
        },
        "seconds_until_start": int(seconds_until),
        "minutes_until_start": round(seconds_until / 60, 1),
        "progress_pct": progress,
        "snooze_until": {
            "start": chosen["start"].isoformat(),
            "plus_3m": (now + timedelta(minutes=3)).isoformat(),
            "plus_5m": (now + timedelta(minutes=5)).isoformat(),
        },
    }
    return result


def _human(result):
    if result["phase"] == "none":
        return "No meeting in progress or starting in the next 14 days."
    m = result["meeting"]
    join = f" Join ({m['platform']}): {m['join_url']}" if m["join_url"] else " No join link found."
    if result["phase"] == "live":
        return f"LIVE ({result['progress_pct']}% through): {m['title']} until {m['end']}.{join}"
    if result["phase"] == "alarm":
        return f"ALARM: {m['title']} starts in {result['minutes_until_start']} min ({m['start']}).{join}"
    return f"Next: {m['title']} in {result['minutes_until_start']} min ({m['start']}).{join}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ics", help="calendar export (.ics)")
    parser.add_argument("--at", help="evaluate at ISO time, e.g. 2026-12-18T09:55:00+08:00 (default: now)")
    parser.add_argument("--lead", type=int, default=5, help="alarm lead minutes (default 5)")
    parser.add_argument("--tz", help="timezone for floating times, e.g. Asia/Shanghai (default UTC)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--fail-on-alarm", action="store_true", help="exit 1 in alarm/live phase, for scripts")
    args = parser.parse_args(argv)
    try:
        with open(args.ics, encoding="utf-8-sig") as handle:
            events = parse_ics(handle.read())
        default_tz = ZoneInfo(args.tz) if args.tz else timezone.utc
        now = datetime.fromisoformat(args.at) if args.at else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=default_tz)
        result = meetings_at(events, now, lead_minutes=args.lead, default_tz=default_tz)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else _human(result))
    return 1 if (args.fail_on_alarm and result["phase"] in ("alarm", "live")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
