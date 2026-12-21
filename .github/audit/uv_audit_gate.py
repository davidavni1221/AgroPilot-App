"""Fails only on critical advisories in a `uv audit --output-format json` report.

uv audit has no severity switch and its report has no severity, so each finding is looked up
in the GitHub Advisory Database. Critical means the GHSA label is critical, or a CVSS score is 9.0
or above. Other findings are printed and pass. A finding with no GHSA id, or a failed lookup,
fails the gate: an unknown severity is not proof that it is below critical.

Usage: python3 uv_audit_gate.py REPORT.json   (GITHUB_TOKEN, if set, raises the API rate limit)
"""

import json
import os
import sys
import urllib.request

API = "https://api.github.com/advisories/"


def lookup(ghsa_id: str) -> tuple[str, float]:
    request = urllib.request.Request(API + ghsa_id, headers={"Accept": "application/vnd.github+json"})
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=20) as response:
        advisory = json.load(response)
    scores = [(s or {}).get("score") or 0 for s in (advisory.get("cvss_severities") or {}).values()]
    return advisory["severity"], max(scores, default=0)


def main(path: str) -> int:
    with open(path) as f:
        report = json.load(f)
    blocking = 0
    for finding in report["vulnerabilities"]:
        package = f"{finding['dependency']['name']} {finding['dependency']['version']}"
        ghsa_ids = [i for i in [finding["id"], *finding["aliases"]] if i.startswith("GHSA-")]
        if not ghsa_ids:
            print(f"UNKNOWN   {package}  {finding['id']}: no GHSA id to look up")
            blocking += 1
            continue
        try:
            severity, score = lookup(ghsa_ids[0])
        except Exception as exc:
            print(f"UNKNOWN   {package}  {ghsa_ids[0]}: lookup failed ({exc})")
            blocking += 1
            continue
        critical = severity == "critical" or score >= 9.0
        blocking += critical
        label = "CRITICAL" if critical else severity.upper()
        print(f"{label:<9} {package}  {ghsa_ids[0]}  cvss {score}  fix: {', '.join(finding['fix_versions']) or 'none'}")
    print(f"{len(report['vulnerabilities'])} finding(s), {blocking} critical or unknown")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
