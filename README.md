# AI Payroll & Timesheet Checker

A cafe/restaurant manager posts the week's timesheets. The workflow parses them,
computes hours and gross pay (overtime over 40h at 1.5x), flags missing punches,
rest breaches under 11 hours and rate mismatches, turns each flag into a plain
question for the manager with AI (never guessing missing hours), writes a short
manager pay briefing with AI, and outputs a payroll summary document — gross pay
per person, overtime, flags, total payroll. Nobody is messaged and no money moves.

Built with n8n + Groq (openai/gpt-oss-120b). No Gmail/Sheets steps.

## How it works

1. **Submit Timesheets** (Webhook POST `/payroll`) — `{business, weekLabel, staff: [{name, rate, submittedRate, shifts: [{day, in, out}]}]}`. A missing clock-out is `out: null`.
2. **Parse Timesheets** (Code) — validates and normalises the sheets.
3. **Compute Hours & Pay** (Code) — per-person hours, regular vs overtime, gross pay at the current rate.
4. **Flag Anomalies** (Code) — MISSING_PUNCH, OVERTIME, RATE_MISMATCH, REST_BREACH (< 11h between shifts). Missing hours are excluded from pay, never guessed.
5. **Flags?** (IF) — if any flag exists, **Review Anomalies** (AI/Groq) turns each flag into a question for the manager; otherwise **Clean Review** notes the payroll is clean.
6. **Manager Briefing** (AI/Groq) — a 4–6 line pay briefing with the totals, flags and questions.
7. **Build Payroll Summary** (Code) — the payroll summary document (HTML + JSON).
8. **Respond — Payroll Document** — returns the summary.

## Live tests (5/5 passed, public webhook)

Demo: Spice House Cafe, week Mon 23 – Fri 27 Nov 2026 (test E to Sat 28 Nov), 6 staff.
Full results in [payroll-TESTS.md](payroll-TESTS.md); payloads and live responses in `tests/`.

| Test | Result |
|---|---|
| A — normal week | HTTP 200. $2,760 for 240h, 0 flags — CLEAN |
| B — Bilal 52h | HTTP 200. 12h overtime at 1.5x, gross $696; total $2,976 — OVERTIME flagged |
| C — Sara missing clock-out Wed | HTTP 200. Sara 32h, $352 — Wednesday hours excluded, not guessed; total $2,672 — MISSING_PUNCH flagged |
| D — Usman old $11 rate vs $12 | HTTP 200. 30h, gross $360 — $30 underpaid; total $2,640 — RATE_MISMATCH flagged |
| E — Ayesha 6 days, 9h rest | HTTP 200. 38h, $494 — 9h rest between Thu 22:00 close and Fri 07:00 open, under the 11h minimum; total $2,734 — REST_BREACH flagged |

## Files

- `payroll.json` — the workflow (import with `n8n import:workflow`)
- `build-payroll-checker.py` — builds `payroll.json`
- `gen-tests.py` — generates the 5 test payloads + independent expected values
- `test-logic.js` — offline check of the workflow's Code-node JS against the payloads
- `payroll-TESTS.md` — full live-test record
- `run-payroll-tests.sh` — runs tests B–E against the public webhook, 75s apart
- `post-text-payroll.txt` — the LinkedIn post text
- `tests/` — test payloads (`test-a..e.json`) and live responses (`test-a..e.response.json`)

## Notes

- Demo timesheets, demo rates in USD. Overtime is paid at 1.5x over 40h/week.
- Stats in the post: OnTheClock 2026 SMB survey (525 owners/decision-makers, Aug 2026) — 63% have made a payroll mistake, paying the wrong amount most common (41%), half spend 3+ hours per pay period. EY 2022 survey of mid-to-large employers (508 respondents, companies 250–10,000 employees) — 1 in 5 payrolls contains errors, $291 average to fix; 2026 update $339.
