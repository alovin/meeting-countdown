# meeting-countdown

Never miss the next meeting: countdown, phase and one-click join link from a
calendar export — locally, with no account and no server.

Calendar banners are easy to miss on a wide monitor. Fullscreen meeting-alarm
apps fix that by taking over the screen a few minutes before a call, with a
countdown and a Join button. This is that decision layer as a
zero-dependency Python CLI: point it at an `.ics` export and it tells you
which meeting matters right now, how long until it starts (or how far through
it you are), and the join link — ready to wire into a fullscreen overlay,
menu-bar widget, tmux status line, or shell prompt.

## Usage

```bash
python3 meeting_countdown.py examples/calendar.ics --at 2026-12-18T09:57:00+08:00
# ALARM: Team standup starts in 3.0 min (2026-12-18T10:00:00+08:00). Join (Google Meet): https://meet.google.com/abc-defg-hij

python3 meeting_countdown.py calendar.ics --json
python3 meeting_countdown.py calendar.ics --lead 10 --fail-on-alarm  # exit 1 in alarm/live
```

Options: `--at ISO_TIME` (evaluate at a fixed time, for testing),
`--lead MINUTES` (alarm window, default 5), `--tz Zone/Name` (timezone for
floating times, default UTC), `--json`, `--fail-on-alarm`.
Exit codes: `0` ok, `1` alarm/live under `--fail-on-alarm`, `2` bad input.

## What it understands

- `.ics` events with `DTSTART`/`DTEND` or `DURATION`, in UTC (`Z`), with
  `TZID=`, or floating; line folding and escaped text; cancelled and all-day
  events are skipped.
- Recurrence: `RRULE:FREQ=DAILY|WEEKLY` with `INTERVAL`, `COUNT`, `UNTIL`.
  Other frequencies are an explicit error, not silently dropped.
- Join links for Zoom, Google Meet, Microsoft Teams, Webex, Slack Huddle,
  FaceTime, Jitsi, Whereby, Discord, GoTo Meeting, BlueJeans, Amazon Chime,
  RingCentral, 8x8 Meet, Zoho Meeting and Nextcloud Talk, found in `URL`,
  `LOCATION` or `DESCRIPTION`.

## Output

Phase is one of `later` (next meeting is outside the lead window), `alarm`
(starts within the lead window), `live` (in progress, with `progress_pct`),
or `none` (nothing in progress or starting within 14 days). JSON output also
includes `seconds_until_start` and snooze targets (`start`, `plus_3m`,
`plus_5m`) for alarm UIs.

## Scope

No calendar sync, no notifications, no camera/mic check, no teleprompter —
feed it an `.ics` file (most calendar apps export one) and render the result
however you like. Your calendar never leaves the machine.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Inspiration

Clean-room reimplementation of the core idea behind
[Final Call](https://www.producthunt.com/products/final-call) (Product Hunt
#25 on 2026-12-16): a fullscreen meeting alarm with countdown and one-click
join across 18 platforms, no account, data stays on your machine. All code
here is original; no Final Call code, copy or brand assets are used.

## License

MIT — see [LICENSE](LICENSE).
