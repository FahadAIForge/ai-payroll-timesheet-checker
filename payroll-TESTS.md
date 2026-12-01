# AI Payroll & Timesheet Checker — LIVE TESTS (5/5 PASSED)

Workflow: **ipklH4sm5IQOD9pS** — https://chuck-jumbo-compress.ngrok-free.dev/workflow/ipklH4sm5IQOD9pS
14 nodes (13 + sticky), active. Webhook: POST `/webhook/payroll`.
Demo: Spice House Cafe, week Mon 23 – Fri 27 Nov 2026 (test E runs to Sat 28 Nov — Ayesha works 6 consecutive days).
6 staff. Rates: Bilal $12, Sara $11, Usman $12, Ayesha $13, Hassan $10, Fatima $11.
Rules: overtime over 40h/week at 1.5x; rest minimum 11h between shifts; missing
clock-out hours are EXCLUDED from pay, never guessed.
Expected values were computed independently in Python (gen-tests.py) AND by
running the workflow's own Code-node JS offline in Node (test-logic.js) — both
agreed exactly before any live test ran.

## A — normal week (ran live 16:32 PST)
All 6 staff, 5 days x 8h = 40h each, every punch present.
**HTTP 200 in 3.2s. Total payroll $2,760 for 240h. Overtime 0h. Flags: 0 — CLEAN.**
Queries: none. Briefing (real Groq): "Total payroll $2760 … No flags detected. No questions pending. Please approve and process the payroll."
Clean Review branch ran (no Review Anomalies call — correct, nothing to review).

## B — overtime (ran live 16:33 PST)
Bilal 52h: Mon–Thu 08:00–18:00 (10h), Fri 08:00–20:00 (12h). Others normal 40h.
**HTTP 200 in 3.7s. Bilal 52h, 12h overtime at 1.5x ($18.00/h), gross $696 (40x$12 + 12x$18).**
**Total payroll $2,976 for 252h. Flags: 1 — OVERTIME (Bilal).**
AI query (real Groq): "Bilal has 12 hours of overtime at $18.00/h for $216.00 — can you confirm these overtime details?"
Briefing (real Groq): total $2,976 for 252h, names the 12h OT and $216, asks to confirm before finalising.

## C — missing clock-out (ran live 16:34 PST)
Sara: Wed clock-in 08:00, clock-out MISSING. Other days 08:00–16:00. Others normal.
**HTTP 200 in 3.1s. Sara 32h, gross $352 — her Wednesday hours EXCLUDED from pay, not guessed.**
**Total payroll $2,672 for 232h. Flags: 1 — MISSING_PUNCH (Sara, Wed).**
AI query (real Groq): "Manager, could you confirm Sara's clock-out time and total hours worked on Wednesday so we can include them in the payroll?"
Briefing (real Groq): total $2,672 for 232h, "MISSING_PUNCH – Sara's hours are excluded until confirmed."

## D — rate mismatch (ran live 16:35 PST)
Usman submitted at the OLD $11/h rate vs current $12/h, 30h worked (Mon–Wed 8h + Thu 6h).
**HTTP 200 in 3.4s. Usman 30h, gross $360 at the current rate — $30 underpaid on 30h.**
**Total payroll $2,640 for 230h. Flags: 1 — RATE_MISMATCH (Usman).**
AI query (real Groq): "Should Usman's hourly rate be updated to $12/h for his 30 hours, resulting in an additional $30?"
Briefing (real Groq): total $2,640 for 230h, flags the rate correction and the $30.

## E — rest breach, 6 consecutive days (ran live 16:37 PST)
Ayesha Mon–Sat (6 days), 38h total: Mon–Wed 08:00–14:00, Thu 14:00–22:00 (late close),
Fri 07:00–13:00 (early open), Sat 08:00–14:00. Others normal.
**HTTP 200 in 3.9s. Ayesha 38h, gross $494. Only 9h rest between Thu 22:00 close and Fri 07:00 open — under the 11h minimum.**
**Total payroll $2,734 for 238h. Flags: 1 — REST_BREACH (Ayesha, 540 min rest, 6 consecutive days).**
AI query (real Groq): "Could you confirm that Ayesha worked six consecutive days and had only 9 hours of rest between her Thursday shift ending at 22:00 and Friday shift starting at 07:00, which is below the 11-hour minimum?"
Briefing (real Groq): total $2,734 for 238h, names the rest breach and asks to verify it.

## Coverage
- Both AI branches ran live: Review Anomalies (tests B–E, real Groq queries with correct numbers) and Clean Review (test A).
- Manager Briefing (real Groq) ran on all 5 tests; every briefing used only the computed numbers.
- No Gmail/Sheets nodes. No money moves, nobody is messaged — output is a summary document (HTML + JSON) for the manager to approve.
- Groq calls spaced 75s+ apart; no 429s. All 5 tests HTTP 200 on the PUBLIC webhook.

## Import notes
- DB backed up first: ~/workspace/n8n-stack/database.sqlite.bak-2026-11-30-payroll
- Import: `n8n import:workflow --input payroll.json` (no --activeState); then SQL set active=1 + activeVersionId=4765befd-40b5-4f89-8fb6-648a9566dcf4; INSERT OR IGNORE webhook_entity (payroll/POST/Submit Timesheets, webhookId 287e5229-d4d2-4c35-af2c-a0b37e0194e5); killed n8n by PID, repair.sh → STACK OK; webhook row re-verified after restart.
- Stack was mid-repair at build start (tunnel 502) — waited for the running repair to finish, tunnel + localhost 200 before importing.
