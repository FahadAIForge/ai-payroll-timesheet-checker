#!/usr/bin/env node
// Offline check of the payroll workflow's Code-node JS (extracted verbatim
// from payroll.json) against the 5 test payloads. Mocks $json / $() only.
// Also runs Build Payroll Summary with a mocked Merge + Manager Briefing.
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync('payroll.json', 'utf8'));
const byName = {};
for (const n of wf.nodes) byName[n.name] = n.parameters.jsCode;

function runAllItems(code, input, extraNodes) {
  const $ = (name) => ({ first: () => ({ json: (extraNodes || {})[name] || {} }) });
  const fn = new Function('$json', '$', code + '\n');
  const out = fn(input, $);
  return out[0].json;
}
function runEachItem(code, input, extraNodes) {
  const $ = (name) => ({ first: () => ({ json: (extraNodes || {})[name] || {} }) });
  const fn = new Function('$json', '$', code + '\n');
  return fn(input, $).json;
}

for (const t of ['a', 'b', 'c', 'd', 'e']) {
  const payload = JSON.parse(fs.readFileSync(`tests/test-${t}.json`, 'utf8'));
  // Webhook nests the POST body under `body`.
  const parsed = runAllItems(byName['Parse Timesheets'], { body: payload });
  const computed = runAllItems(byName['Compute Hours & Pay'], parsed);
  const flagged = runAllItems(byName['Flag Anomalies'], computed);
  // Branch simulation: flags -> Parse Review with mocked AI output; no flags -> Clean Review.
  let merged;
  if (flagged.hasFlags) {
    const aiOut = { output: JSON.stringify({ queries: ['MOCK: manager, please confirm the flagged items.'] }) };
    merged = runEachItem(byName['Parse Review'], aiOut, { 'Flag Anomalies': flagged });
  } else {
    merged = runEachItem(byName['Clean Review'], flagged);
  }
  const summary = runAllItems(byName['Build Payroll Summary'], {},
    { 'Merge': merged, 'Manager Briefing': { output: 'MOCK briefing: total payroll $' + flagged.totalPayroll + '.' } });
  console.log(`test ${t}: totalPayroll=$${flagged.totalPayroll} totalHours=${flagged.totalHours} OT=${flagged.totalOvertimeHours}h flagCount=${flagged.flagCount} flags=${JSON.stringify(flagged.flags.map(f => f.type + ':' + f.staff))} queries=${merged.queries.length} htmlLen=${summary.html.length} droppedShifts=${parsed.droppedShifts}`);
  if (summary.html.indexOf('Payroll Summary') < 0) throw new Error('test ' + t + ': html missing title');
}
console.log('OFFLINE LOGIC CHECK PASSED');
