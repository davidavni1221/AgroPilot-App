// Fails only on critical findings in an `npm audit --json` report: the same rule as
// `npm audit --audit-level=critical`, but read from a file, so a fixture can prove it.
// Other findings are printed and pass.
//
// Usage: node npm_audit_gate.mjs REPORT.json
import { readFileSync } from "node:fs";

const report = JSON.parse(readFileSync(process.argv[2], "utf8"));
for (const [name, finding] of Object.entries(report.vulnerabilities)) {
  console.log(`${finding.severity.toUpperCase().padEnd(9)} ${name} ${finding.range}`);
}
const counts = report.metadata.vulnerabilities;
console.log(`${counts.total} finding(s), ${counts.critical} critical`);
process.exit(counts.critical > 0 ? 1 : 0);
