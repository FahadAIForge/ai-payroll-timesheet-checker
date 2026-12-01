#!/usr/bin/env python3
"""Generate the 5 live-test payloads for the AI Payroll & Timesheet Checker
and print the INDEPENDENTLY computed expected values (plain Python maths —
cross-checked against the workflow's own Code-node JS by test-logic.js).

Demo: Spice House Cafe, week Mon 23 – Fri 27 Nov 2026 (test E runs to Sat 28
because Ayesha works 6 consecutive days). 6 staff.
Rates: Bilal $12, Sara $11, Usman $12, Ayesha $13, Hassan $10, Fatima $11.
Overtime: over 40h/week at 1.5x. Rest minimum: 11h between shifts.
"""
import json, os

D = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(D, "tests")

NORMAL = [("Mon", "08:00", "16:00"), ("Tue", "08:00", "16:00"),
          ("Wed", "08:00", "16:00"), ("Thu", "08:00", "16:00"),
          ("Fri", "08:00", "16:00")]

RATES = {"Bilal": 12, "Sara": 11, "Usman": 12, "Ayesha": 13, "Hassan": 10, "Fatima": 11}

def shifts(spec):
    return [{"day": d, "in": i, "out": o} for d, i, o in spec]

def person(name, spec, submitted=None):
    p = {"name": name, "rate": RATES[name], "shifts": shifts(spec)}
    if submitted is not None:
        p["submittedRate"] = submitted
    return p

def expected(payload):
    """Independent expected values: totals + flags (same rules as the workflow)."""
    order = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    def mins(t):
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    total_pay = 0.0
    total_h = 0.0
    total_ot = 0.0
    flags = []
    per = {}
    for s in payload["staff"]:
        rate = s["rate"]
        sub = s.get("submittedRate", rate)
        tot = 0.0
        missing = []
        for sh in s["shifts"]:
            if sh["out"] is None:
                missing.append(sh["day"])
                continue
            tot += (mins(sh["out"]) - mins(sh["in"])) / 60
        reg = min(tot, 40)
        ot = max(0.0, tot - 40)
        gross = round(reg * rate + ot * rate * 1.5, 2)
        under = round(gross - (reg * sub + ot * sub * 1.5), 2)
        total_pay = round(total_pay + gross, 2)
        total_h = round(total_h + tot, 2)
        total_ot = round(total_ot + ot, 2)
        per[s["name"]] = {"hours": tot, "ot": ot, "gross": gross}
        for d in missing:
            flags.append(("MISSING_PUNCH", s["name"], d))
        if ot > 0:
            flags.append(("OVERTIME", s["name"], ot))
        if sub != rate:
            flags.append(("RATE_MISMATCH", s["name"], under))
        ss = sorted(s["shifts"], key=lambda x: (order[x["day"]], mins(x["in"])))
        consec = run = 1
        for a, b in zip(ss, ss[1:]):
            if order[b["day"]] == order[a["day"]] + 1:
                run += 1
                consec = max(consec, run)
            else:
                run = 1
        for a, b in zip(ss, ss[1:]):
            if a["out"] is None:
                continue
            rest = (order[b["day"]] * 1440 + mins(b["in"])) - (order[a["day"]] * 1440 + mins(a["out"]))
            if rest < 660:
                flags.append(("REST_BREACH", s["name"], rest, consec))
    return {"totalPayroll": total_pay, "totalHours": total_h,
            "totalOvertimeHours": total_ot, "flags": flags, "per": per}

TESTS = {}

# A: normal week — everyone 5x8h = 40h, no flags.
TESTS["a"] = {"business": "Spice House Cafe", "weekLabel": "Mon 23 – Fri 27 Nov 2026",
              "staff": [person(n, NORMAL) for n in RATES]}

# B: Bilal 52h (Mon-Thu 10h, Fri 12h) @ $12 -> 12h OT, gross $696.
bilal_b = [("Mon", "08:00", "18:00"), ("Tue", "08:00", "18:00"),
           ("Wed", "08:00", "18:00"), ("Thu", "08:00", "18:00"),
           ("Fri", "08:00", "20:00")]
TESTS["b"] = {"business": "Spice House Cafe", "weekLabel": "Mon 23 – Fri 27 Nov 2026",
              "staff": [person("Bilal", bilal_b)] +
                       [person(n, NORMAL) for n in RATES if n != "Bilal"]}

# C: Sara missing clock-out Wed -> Wed excluded (32h, gross $352).
sara_c = [("Mon", "08:00", "16:00"), ("Tue", "08:00", "16:00"),
          ("Wed", "08:00", None), ("Thu", "08:00", "16:00"),
          ("Fri", "08:00", "16:00")]
TESTS["c"] = {"business": "Spice House Cafe", "weekLabel": "Mon 23 – Fri 27 Nov 2026",
              "staff": [person("Sara", sara_c)] +
                       [person(n, NORMAL) for n in RATES if n != "Sara"]}

# D: Usman submitted at old $11 vs current $12, 30h -> underpaid $30.
usman_d = [("Mon", "08:00", "16:00"), ("Tue", "08:00", "16:00"),
           ("Wed", "08:00", "16:00"), ("Thu", "08:00", "14:00")]
TESTS["d"] = {"business": "Spice House Cafe", "weekLabel": "Mon 23 – Fri 27 Nov 2026",
              "staff": [person("Usman", usman_d, submitted=11)] +
                       [person(n, NORMAL) for n in RATES if n != "Usman"]}

# E: Ayesha 6 consecutive days, 38h, Thu 22:00 close -> Fri 07:00 open = 9h rest.
ayesha_e = [("Mon", "08:00", "14:00"), ("Tue", "08:00", "14:00"),
            ("Wed", "08:00", "14:00"), ("Thu", "14:00", "22:00"),
            ("Fri", "07:00", "13:00"), ("Sat", "08:00", "14:00")]
TESTS["e"] = {"business": "Spice House Cafe", "weekLabel": "Mon 23 – Sat 28 Nov 2026",
              "staff": [person("Ayesha", ayesha_e)] +
                       [person(n, NORMAL) for n in RATES if n != "Ayesha"]}

os.makedirs(OUT, exist_ok=True)
for t, payload in TESTS.items():
    with open(os.path.join(OUT, f"test-{t}.json"), "w") as f:
        json.dump(payload, f, indent=1)
    exp = expected(payload)
    print(f"test {t}: totalPayroll=${exp['totalPayroll']} totalHours={exp['totalHours']} "
          f"OT={exp['totalOvertimeHours']}h flags={exp['flags']}")
    for name, v in exp["per"].items():
        if name in ("Bilal", "Sara", "Usman", "Ayesha") and t in ("b", "c", "d", "e"):
            print(f"   {name}: {v}")
print("payloads written to", OUT)
