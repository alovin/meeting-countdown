import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meeting_countdown import find_meeting_link, meetings_at, parse_ics

ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:1
SUMMARY:Standup
DTSTART;TZID=Asia/Shanghai:20261218T100000
DTEND;TZID=Asia/Shanghai:20261218T103000
LOCATION:https://meet.google.com/abc-defg-hij
RRULE:FREQ=DAILY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:Review\\, final
DTSTART:20261218T040000Z
DURATION:PT1H
DESCRIPTION:Join https://us02web.zoom.us/j/123456789?pwd=x
END:VEVENT
BEGIN:VEVENT
UID:3
SUMMARY:Cancelled
DTSTART:20261218T015500Z
DTEND:20261218T020500Z
STATUS:CANCELLED
END:VEVENT
BEGIN:VEVENT
UID:4
SUMMARY:Holiday
DTSTART;VALUE=DATE:20261219
END:VEVENT
END:VCALENDAR
"""


def at(text):
    return datetime.fromisoformat(text)


class LinkTests(unittest.TestCase):
    def test_platforms(self):
        cases = [
            ("https://us02web.zoom.us/j/123?pwd=x", "Zoom"),
            ("https://meet.google.com/abc-defg-hij", "Google Meet"),
            ("https://teams.microsoft.com/l/meetup-join/19%3ameeting", "Microsoft Teams"),
            ("https://meet.jit.si/room", "Jitsi"),
            ("https://facetime.apple.com/join#v=1", "FaceTime"),
        ]
        for url, platform in cases:
            found_platform, found_url = find_meeting_link(f"join: {url}.")
            self.assertEqual(found_platform, platform)
            self.assertEqual(found_url, url)

    def test_no_link(self):
        self.assertEqual(find_meeting_link("Room 3", "https://example.com/doc"), (None, None))


class PhaseTests(unittest.TestCase):
    def setUp(self):
        self.events = parse_ics(ICS)

    def test_alarm_within_lead(self):
        # 09:57 Shanghai = 01:57 UTC, standup starts 10:00 Shanghai.
        result = meetings_at(self.events, at("2026-12-18T01:57:00+00:00"))
        self.assertEqual(result["phase"], "alarm")
        self.assertEqual(result["meeting"]["title"], "Standup")
        self.assertEqual(result["meeting"]["platform"], "Google Meet")
        self.assertEqual(result["minutes_until_start"], 3.0)

    def test_later_outside_lead(self):
        result = meetings_at(self.events, at("2026-12-18T01:30:00+00:00"))
        self.assertEqual(result["phase"], "later")

    def test_live_progress_and_duration(self):
        result = meetings_at(self.events, at("2026-12-18T04:30:00+00:00"))
        self.assertEqual(result["phase"], "live")
        self.assertEqual(result["meeting"]["title"], "Review, final")
        self.assertEqual(result["progress_pct"], 50.0)
        self.assertEqual(result["meeting"]["platform"], "Zoom")

    def test_cancelled_and_allday_ignored(self):
        result = meetings_at(self.events, at("2026-12-18T02:00:00+00:00"))
        self.assertNotEqual(result["meeting"]["title"], "Cancelled")

    def test_recurrence_next_day(self):
        result = meetings_at(self.events, at("2026-12-19T01:57:00+00:00"))
        self.assertEqual(result["phase"], "alarm")
        self.assertEqual(result["meeting"]["title"], "Standup")

    def test_none_after_count_exhausted(self):
        result = meetings_at(self.events, at("2027-01-10T00:00:00+00:00"))
        self.assertEqual(result["phase"], "none")


class CliTests(unittest.TestCase):
    def test_example_end_to_end(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [sys.executable, str(root / "meeting_countdown.py"),
             str(root / "examples" / "calendar.ics"),
             "--at", "2026-12-18T09:57:00+08:00", "--json"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["phase"], "alarm")
        self.assertEqual(data["meeting"]["join_url"], "https://meet.google.com/abc-defg-hij")


if __name__ == "__main__":
    unittest.main()
