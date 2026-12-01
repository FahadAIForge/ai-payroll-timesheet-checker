#!/usr/bin/env python3
"""Build the AI Payroll & Timesheet Checker workflow JSON (n8n 2.47.7).

Pattern source: delivery-route.json (same stack, live-tested 5/5).
Design: PREVIEW for 2026-12-01 in posts-log.md — a cafe manager POSTs the
week's timesheets (staff, clock-in/out, hourly rate). Code nodes compute
hours, overtime over 40h at 1.5x, and flag missing punches, rest breaches
(<11h between shifts) and rate mismatches deterministically. An AI agent
reviews the anomalies into questions for the manager (never guesses missing
hours), a second AI writes a manager pay briefing, and the output is a
payroll summary DOCUMENT (gross pay per person, overtime, flags, total
payroll). Nobody is messaged and no money moves.
No Gmail/Sheets nodes (VM egress proxy blocks them). No Form Trigger.
"""
import json
import uuid

OUT = "/home/hatch/workspace/linkedin/staged/2026-11-30-payroll-timesheet/payroll.json"
WEBHOOK_ID = str(uuid.uuid4())


def uid():
    return str(uuid.uuid4())


PARSE_JS = r"""const body = $json.body || $json;
const business = body.business || 'Business';
const weekLabel = body.weekLabel || '';
const staffIn = Array.isArray(body.staff) ? body.staff : [];
const DAY_ORDER = {Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6};
function parseTime(t) {
  if (typeof t !== 'string') return null;
  const m = t.match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const mins = (+m[1]) * 60 + (+m[2]);
  if (mins < 0 || mins >= 1440) return null;
  return mins;
}
const staff = [];
let droppedShifts = 0;
for (const s of staffIn) {
  const rate = Number(s.rate);
  if (!s.name || !isFinite(rate) || rate <= 0) continue;
  const submittedRate = (s.submittedRate === undefined || s.submittedRate === null) ? rate : Number(s.submittedRate);
  const shifts = [];
  for (const sh of (Array.isArray(s.shifts) ? s.shifts : [])) {
    if (!sh.day || !(sh.day in DAY_ORDER)) { droppedShifts++; continue; }
    const inMin = parseTime(sh.in);
    if (inMin === null) { droppedShifts++; continue; }
    const outMin = (sh.out === null || sh.out === undefined) ? null : parseTime(sh.out);
    if (sh.out !== null && sh.out !== undefined && outMin === null) { droppedShifts++; continue; }
    shifts.push({day: sh.day, dayOrder: DAY_ORDER[sh.day], in: sh.in, inMin, out: (sh.out || null), outMin});
  }
  staff.push({name: String(s.name), rate, submittedRate: isFinite(submittedRate) ? submittedRate : rate, shifts});
}
if (!staff.length) throw new Error('No valid staff after parsing');
return [{json: {business, weekLabel, staff, staffCount: staff.length, droppedShifts}}];"""

COMPUTE_JS = r"""const d = $json;
function round2(x) { return Math.round(x * 100) / 100; }
const staff = d.staff.map(s => {
  const days = [];
  let totalHours = 0;
  const missingPunchDays = [];
  for (const sh of s.shifts) {
    if (sh.outMin === null) { missingPunchDays.push(sh.day); days.push({day: sh.day, in: sh.in, out: null, hours: 0, missing: true}); continue; }
    if (sh.outMin <= sh.inMin) { missingPunchDays.push(sh.day); days.push({day: sh.day, in: sh.in, out: sh.out, hours: 0, missing: true, invalid: true}); continue; }
    const hours = round2((sh.outMin - sh.inMin) / 60);
    totalHours = round2(totalHours + hours);
    days.push({day: sh.day, in: sh.in, out: sh.out, hours, missing: false});
  }
  const regularHours = Math.min(totalHours, 40);
  const overtimeHours = round2(Math.max(0, totalHours - 40));
  const gross = round2(regularHours * s.rate + overtimeHours * s.rate * 1.5);
  const paidAtSubmitted = round2(regularHours * s.submittedRate + overtimeHours * s.submittedRate * 1.5);
  return Object.assign({}, s, {days, totalHours, regularHours, overtimeHours, gross, paidAtSubmitted, underpaid: round2(gross - paidAtSubmitted), missingPunchDays});
});
return [{json: Object.assign({}, d, {staff})}];"""

FLAG_JS = r"""const d = $json;
function fmtDur(mins) { const h = Math.floor(mins / 60), m = Math.round(mins % 60); return h + 'h ' + String(m).padStart(2, '0') + 'm'; }
const flags = [];
let totalPayroll = 0, totalHours = 0, totalOvertimeHours = 0;
for (const s of d.staff) {
  totalPayroll = Math.round((totalPayroll + s.gross) * 100) / 100;
  totalHours = Math.round((totalHours + s.totalHours) * 100) / 100;
  totalOvertimeHours = Math.round((totalOvertimeHours + s.overtimeHours) * 100) / 100;
  for (const day of s.missingPunchDays) {
    flags.push({staff: s.name, type: 'MISSING_PUNCH', day, detail: s.name + ' has no clock-out on ' + day + ' — those hours are EXCLUDED from pay, not guessed. Ask the manager to confirm the hours before paying.'});
  }
  if (s.overtimeHours > 0) {
    flags.push({staff: s.name, type: 'OVERTIME', hours: s.overtimeHours, detail: s.name + ' worked ' + s.totalHours + 'h this week — ' + s.overtimeHours + 'h overtime at 1.5x ($' + (s.rate * 1.5).toFixed(2) + '/h). Overtime pay: $' + (s.overtimeHours * s.rate * 1.5).toFixed(2) + '.'});
  }
  if (s.submittedRate !== s.rate) {
    const diff = s.underpaid;
    flags.push({staff: s.name, type: 'RATE_MISMATCH', submittedRate: s.submittedRate, currentRate: s.rate, hours: s.totalHours, amount: Math.abs(diff), detail: s.name + ' was submitted at $' + s.submittedRate.toFixed(2) + '/h but the current rate is $' + s.rate.toFixed(2) + '/h — ' + (diff > 0 ? 'underpaid by $' + diff.toFixed(2) : 'overpaid by $' + Math.abs(diff).toFixed(2)) + ' on ' + s.totalHours + 'h.'});
  }
  const sorted = s.shifts.slice().sort((a, b) => (a.dayOrder - b.dayOrder) || (a.inMin - b.inMin));
  let maxConsec = 1, run = 1;
  for (let i = 1; i < sorted.length; i++) {
    if (sorted[i].dayOrder === sorted[i - 1].dayOrder + 1) { run++; maxConsec = Math.max(maxConsec, run); } else { run = 1; }
  }
  s.consecutiveDays = maxConsec;
  for (let i = 1; i < sorted.length; i++) {
    const prev = sorted[i - 1], cur = sorted[i];
    if (prev.outMin === null || cur.inMin === null) continue;
    const rest = (cur.dayOrder * 1440 + cur.inMin) - (prev.dayOrder * 1440 + prev.outMin);
    if (rest < 660) {
      flags.push({staff: s.name, type: 'REST_BREACH', restMinutes: rest, consecutiveDays: maxConsec, detail: s.name + ' had only ' + fmtDur(rest) + ' rest between the ' + prev.day + ' shift (ended ' + prev.out + ') and the ' + cur.day + ' shift (started ' + cur.in + ') — under the 11h minimum. ' + s.name + ' worked ' + maxConsec + ' days in a row this week.'});
    }
  }
}
const hasFlags = flags.length > 0;
return [{json: Object.assign({}, d, {flags, flagCount: flags.length, hasFlags, totalPayroll, totalHours, totalOvertimeHours})}];"""

PARSE_REVIEW_JS = r"""// The AI Agent outputs {output: '<json>'} only — recover the queries via paired item.
const base = $('Flag Anomalies').first().json;
const raw = $json.output;
let rec = null, text = '';
if (raw && typeof raw === 'object') { rec = raw; text = JSON.stringify(raw); }
else if (typeof raw === 'string') {
  text = raw.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '').trim();
  try { rec = JSON.parse(text); }
  catch (e) {
    const m = text.match(/\{[\s\S]*\}/);
    if (m) { try { rec = JSON.parse(m[0]); } catch (e2) { rec = null; } }
  }
}
let queries = (rec && Array.isArray(rec.queries)) ? rec.queries.map(String) : [];
if (!queries.length) {
  // Deterministic fallback: one question per flag, from the computed data only.
  queries = base.flags.map(f => {
    if (f.type === 'MISSING_PUNCH') return 'Please confirm ' + f.staff + '\'s hours for ' + f.day + ' — the clock-out is missing and those hours are excluded from pay until confirmed.';
    if (f.type === 'OVERTIME') return 'Confirm ' + f.staff + '\'s ' + f.hours + 'h overtime is approved before paying it at 1.5x.';
    if (f.type === 'RATE_MISMATCH') return 'Confirm ' + f.staff + '\'s rate — submitted $' + f.submittedRate + '/h, current rate $' + f.currentRate + '/h. Pay at the current rate?';
    if (f.type === 'REST_BREACH') return 'Check ' + f.staff + '\'s short rest (' + f.restMinutes + ' minutes) — is the next shift start correct, or should it move?';
    return 'Please review the flag for ' + f.staff + '.';
  });
}
return {json: Object.assign({}, base, {queries, aiRawReview: text})};"""

CLEAN_JS = r"""return {json: Object.assign({}, $json, {queries: [], reviewNote: 'No anomalies — every punch is present, no overtime, no rate mismatches, no short rests.'})};"""

BUILD_SUMMARY_JS = r"""// Summary data comes from the Merge node (Parse Review or Clean Review branch).
const d = $('Merge').first().json;
const briefing = ($('Manager Briefing').first().json.output || '').toString();
function money(n) { return '$' + Number(n).toFixed(2); }
const rows = d.staff.map(s => {
  const fl = d.flags.filter(f => f.staff === s.name).map(f => f.type).join(', ');
  return '<tr><td>' + s.name + '</td><td>' + money(s.rate) + '/h</td><td>' + s.totalHours + '</td><td>' + s.regularHours + '</td><td>' + s.overtimeHours + '</td><td>' + money(s.gross) + '</td><td>' + (fl || '—') + '</td></tr>';
}).join('');
const flagRows = d.flags.length ? d.flags.map(f => '<li><b>' + f.type + ' — ' + f.staff + ':</b> ' + f.detail + '</li>').join('') : '<li>No flags — payroll is clean.</li>';
const queryRows = d.queries.length ? d.queries.map(q => '<li>' + q + '</li>').join('') : '<li>None — nothing to resolve before paying.</li>';
const missNote = d.flags.some(f => f.type === 'MISSING_PUNCH') ? '<p><b>Missing hours are excluded from pay, never guessed.</b> Confirm them with the manager first.</p>' : '';
const html = '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Payroll Summary</title><style>body{font-family:Arial,sans-serif;margin:32px;color:#222}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccc;padding:8px;text-align:left}th{background:#f2f2f2}</style></head><body><h1>Payroll Summary — ' + d.business + '</h1><p>Week: ' + d.weekLabel + ' · ' + d.staffCount + ' staff · Total hours ' + d.totalHours + ' (overtime ' + d.totalOvertimeHours + 'h) · <b>Total payroll ' + money(d.totalPayroll) + '</b> · Flags: ' + d.flagCount + '</p><table><tr><th>Staff</th><th>Rate</th><th>Total h</th><th>Regular h</th><th>OT h</th><th>Gross pay</th><th>Flags</th></tr>' + rows + '</table><h2>Flags</h2><ul>' + flagRows + '</ul><h2>Questions for the manager</h2><ul>' + queryRows + '</ul><h2>Manager briefing</h2><p>' + briefing.replace(/\n/g, '<br>') + '</p>' + missNote + '<p>Demo timesheets. Overtime is paid at 1.5x over 40h/week. No money moves and nobody is messaged — this is a summary document for the manager to approve.</p></body></html>';
return [{json: {html, business: d.business, weekLabel: d.weekLabel, staffCount: d.staffCount, staff: d.staff, totalPayroll: d.totalPayroll, totalHours: d.totalHours, totalOvertimeHours: d.totalOvertimeHours, flags: d.flags, flagCount: d.flagCount, queries: d.queries, briefing}}];"""


def code_node(name, js, pos, mode=None):
    params = {"jsCode": js}
    if mode:
        params["mode"] = mode
    return {
        "id": uid(), "name": name, "type": "n8n-nodes-base.code",
        "typeVersion": 2, "position": pos, "parameters": params,
    }


def agent_node(name, text_expr, system_msg, pos):
    return {
        "id": uid(), "name": name, "type": "@n8n/n8n-nodes-langchain.agent",
        "typeVersion": 3.1, "position": pos,
        "parameters": {
            "promptType": "define",
            "text": text_expr,
            "options": {"systemMessage": system_msg},
        },
    }


REVIEW_TEXT = ("={{ '<context>You are a payroll assistant for a small cafe. A deterministic checker has already computed hours and pay — your job is only to turn its flags into plain questions for the manager.</context>' + "
               "'<task>Return ONE JSON object.</task>' + "
               "'<input>Business: ' + $json.business + '. Week: ' + $json.weekLabel + '. Total payroll: $' + $json.totalPayroll + '. Flags: ' + JSON.stringify($json.flags) + '.</input>' + "
               "'<format>Return ONLY this JSON, no other text: {\"queries\": [\"...\"]}. One short question per flag, in plain English, addressed to the manager.</format>' + "
               "'<rules>Ask one question per flag. Never guess missing hours — ask the manager to confirm them. Never invent a rate, hour or amount — use only the numbers in the flags. Never say the payroll is clean when flags exist.</rules>' }}")

BRIEF_TEXT = ("={{ '<context>You are a payroll assistant writing a short pay briefing for a small cafe manager.</context>' + "
              "'<task>Write a 4-6 line briefing as plain text (no JSON, no markdown headers).</task>' + "
              "'<input>Business: ' + $json.business + '. Week: ' + $json.weekLabel + '. Staff: ' + $json.staff.map(s => s.name + ' ' + s.totalHours + 'h, gross $' + s.gross.toFixed(2) + (s.overtimeHours > 0 ? ' (' + s.overtimeHours + 'h OT)' : '')).join('; ') + '. Total payroll: $' + $json.totalPayroll + ' for ' + $json.totalHours + 'h. Flags: ' + $json.flagCount + ' (' + $json.flags.map(f => f.type + ' ' + f.staff).join(', ') + '). Questions for the manager: ' + ($json.queries.length ? $json.queries.join(' ') : 'None — payroll is clean.') + '.</input>' + "
              "'<format>Plain text, 4-6 short lines. First line: the total payroll and week. Then one line per flag, if any. Then the questions to resolve before paying. End with what to do next.</format>' + "
              "'<rules>Use only the numbers given. Never invent a staff member, hour or amount. If a punch is missing, say the hours are excluded until confirmed — never guess them.</rules>' }}")

nodes = [
    {
        "id": uid(), "name": "README Note", "type": "n8n-nodes-base.stickyNote",
        "typeVersion": 1, "position": [0, 0],
        "parameters": {
            "color": 4,
            "content": "## AI Payroll & Timesheet Checker (demo cafe, Peshawar)\nA manager POSTs the week's timesheets (staff, clock-in/out, hourly rate). The workflow parses the sheets, computes hours + gross pay (overtime over 40h at 1.5x), flags missing punches, rest breaches under 11h and rate mismatches deterministically, AI turns the flags into questions for the manager (never guesses missing hours), AI writes a short manager pay briefing, and the output is a payroll summary document (gross pay per person, overtime, flags, total payroll). Nobody is messaged and no money moves. Demo timesheets — Spice House Cafe, week Mon 23 – Fri 27 Nov 2026 (Sat 28 for the 6-day test). No email/sheet step (no Google APIs on this VM).",
            "height": 300, "width": 460,
        },
    },
    {
        "id": uid(), "name": "Submit Timesheets", "type": "n8n-nodes-base.webhook",
        "typeVersion": 2, "position": [0, 320],
        "notes": "POST the week's timesheets here (JSON): {business, weekLabel, staff: [{name, rate, submittedRate, shifts: [{day, in, out}]}]}. Missing clock-out = out: null (hours excluded, never guessed).",
        "parameters": {"httpMethod": "POST", "options": {}, "path": "payroll", "responseMode": "responseNode"},
        "webhookId": WEBHOOK_ID,
    },
    code_node("Parse Timesheets", PARSE_JS, [260, 320]),
    code_node("Compute Hours & Pay", COMPUTE_JS, [520, 320]),
    code_node("Flag Anomalies", FLAG_JS, [780, 320]),
    {
        "id": uid(), "name": "Flags?", "type": "n8n-nodes-base.if",
        "typeVersion": 2.2, "position": [1040, 320],
        "parameters": {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
                "conditions": [{
                    "id": uid(),
                    "leftValue": "={{ $json.hasFlags }}",
                    "rightValue": True,
                    "operator": {"type": "boolean", "operation": "equals"},
                }],
                "combinator": "and",
            },
            "looseTypeValidation": False, "options": {},
        },
    },
    agent_node("Review Anomalies", REVIEW_TEXT,
               "You are a payroll assistant for a small cafe. Return ONLY the JSON object in the requested format — no other text, no markdown.",
               [1300, 160]),
    code_node("Parse Review", PARSE_REVIEW_JS, [1560, 160], mode="runOnceForEachItem"),
    code_node("Clean Review", CLEAN_JS, [1300, 480], mode="runOnceForEachItem"),
    {
        "id": uid(), "name": "Merge", "type": "n8n-nodes-base.merge",
        "typeVersion": 3, "position": [1820, 320],
        "parameters": {"mode": "append", "numberInputs": 2, "options": {}},
    },
    agent_node("Manager Briefing", BRIEF_TEXT,
               "You are a payroll assistant. Write a short plain-text manager briefing — no JSON, no markdown headers.",
               [2080, 320]),
    {
        "id": uid(), "name": "Groq Chat Model", "type": "@n8n/n8n-nodes-langchain.lmChatGroq",
        "typeVersion": 1, "position": [2340, 160],
        "parameters": {"model": "openai/gpt-oss-120b", "options": {"temperature": 0.3, "maxTokensToSample": 8000}},
        "credentials": {"groqApi": {"id": "7JX1ltl0qs1xrSEY", "name": "Groq account"}},
    },
    code_node("Build Payroll Summary", BUILD_SUMMARY_JS, [2340, 320]),
    {
        "id": uid(), "name": "Respond — Payroll Document", "type": "n8n-nodes-base.respondToWebhook",
        "typeVersion": 1.1, "position": [2600, 320],
        "parameters": {
            "respondWith": "text",
            "responseBody": "={{ JSON.stringify($json) }}",
            "options": {"responseHeaders": {"entries": [{"name": "Content-Type", "value": "application/json; charset=utf-8"}]}},
        },
    },
]

connections = {
    "Submit Timesheets": {"main": [[{"index": 0, "node": "Parse Timesheets", "type": "main"}]]},
    "Parse Timesheets": {"main": [[{"index": 0, "node": "Compute Hours & Pay", "type": "main"}]]},
    "Compute Hours & Pay": {"main": [[{"index": 0, "node": "Flag Anomalies", "type": "main"}]]},
    "Flag Anomalies": {"main": [[{"index": 0, "node": "Flags?", "type": "main"}]]},
    "Flags?": {"main": [
        [{"index": 0, "node": "Review Anomalies", "type": "main"}],
        [{"index": 0, "node": "Clean Review", "type": "main"}],
    ]},
    "Review Anomalies": {"main": [[{"index": 0, "node": "Parse Review", "type": "main"}]]},
    "Parse Review": {"main": [[{"index": 0, "node": "Merge", "type": "main"}]]},
    "Clean Review": {"main": [[{"index": 1, "node": "Merge", "type": "main"}]]},
    "Merge": {"main": [[{"index": 0, "node": "Manager Briefing", "type": "main"}]]},
    "Manager Briefing": {"main": [[{"index": 0, "node": "Build Payroll Summary", "type": "main"}]]},
    "Build Payroll Summary": {"main": [[{"index": 0, "node": "Respond — Payroll Document", "type": "main"}]]},
    "Groq Chat Model": {"ai_languageModel": [[
        {"index": 0, "node": "Review Anomalies", "type": "ai_languageModel"},
        {"index": 0, "node": "Manager Briefing", "type": "ai_languageModel"},
    ]]},
}

wf = {
    "active": False,
    "connections": connections,
    "name": "AI Payroll & Timesheet Checker",
    "nodes": nodes,
    "pinData": {},
    "settings": {"executionOrder": "v1"},
}

with open(OUT, "w") as f:
    json.dump(wf, f, indent=1)

print("wrote", OUT, "nodes:", len(nodes), "webhookId:", WEBHOOK_ID)
