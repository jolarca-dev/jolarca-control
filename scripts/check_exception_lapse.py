#!/usr/bin/env python3
"""check_exception_lapse.py — the risk-acceptance register has a deadline and nothing enforced it.

jolarca-control — marketplace (jolarca-dev) governance control plane.
SOC 2 CC6.1/CC8.1 · ISO/IEC 27001 A.5.3, A.8.32 · PCI-DSS 12.10.1

WHY THIS EXISTS (measured 2026-11-21)
---------------------------------------------------------------------------
`policy/compliance-gates.yml` `exceptions.active` is the dated risk-acceptance register. Its
own header (D-25) requires every entry to carry an ISO-8601 `expires` and an `approved_by`, and
says "on <date> the gate goes red by itself … a lapse is closed by a PR that restates the
controls, not by silence." Measured, that claim was false for this file: `compliance_check.py`
loads `compliance-gates.yml` but reads only `gates` and `enforcement_matrix` — it never touches
`exceptions.active` — so an expired exception stays green forever. `D-58` (production apply
requires human approval) is `expires: 2026-11-16`, i.e. lapsed 5 days before this was written,
and every local gate reported 0. The credential register got a lapse gate (`check_secret_
inventory.sh`, D-80); the exception register — the more consequential one, because it is what
authorises a KNOWN gap — got none. This closes that asymmetry.

It is the D-80 shape precisely: a control whose own record says "red by design", wired to
nothing, reports green forever. So this script must be INVOKED (see the Makefile `exceptions-
lapse` target and the `Deploy Gates` advisory step), not merely exist.

RULES (per `exceptions.active` entry)
---------------------------------------------------------------------------
  · `expires` present and an ISO-8601 date      — else finding (1): a dated record is not optional
  · that date is NOT in the past                — else finding (1): lapsed, restate or close it
  · `approved_by` present                       — else finding (1): an unapproved exception is not
                                                  one; AGENTS.md §1 puts approval in a dated record
  · within WARN_DAYS of expiry                   — notice only, never a fail: a near-miss is not a
                                                  lapse, and a permanently-red gate trains ignoring

EXIT CODES (AGENTS.md §3 — never a silent pass)
   0  every active exception is dated, approved, and unexpired
   1  findings — an entry is lapsed, undated, unapproved, or carries an unparseable date
   2  could not verify — the file is missing/unreadable/unparseable, or has no `exceptions.active`
      list at all (a structural surprise is never read as "no exceptions, all clear")

Offline, credential-free, no network: it reads one YAML mapping and prints metadata only. No
secret value is ever emitted — the register holds gate descriptions, not credentials.
"""

from __future__ import annotations

import datetime as _dt
import pathlib
import sys
from typing import Any

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATES_PATH = ROOT / "policy" / "compliance-gates.yml"
# A 90-day exception window means a forgotten one is still live for a quarter. Warn inside the
# last two weeks so a lapse is prevented, not just reported — mirrors WARN_DAYS in
# check_secret_inventory.sh.
WARN_DAYS = 14


def _entry_label(entry: dict[str, Any], index: int) -> str:
    """Best-effort human identifier for an exception; never assume a field exists."""
    return str(entry.get("id") or (entry.get("gate") or "")[:48] or f"<entry {index}>")


def _parse_date(value: str) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        return None


def check(entries: list[Any], today: _dt.date) -> tuple[list[str], list[str]]:
    """Pure over `entries` + `today` so a fixture needs no clock monkeypatch (AGENTS.md §7:
    the fixture must be able to fail deterministically). Returns (findings, notices)."""
    findings: list[str] = []
    notices: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            findings.append(f"exceptions.active[{index}] is not a mapping — cannot read its dates")
            continue
        label = _entry_label(entry, index)

        expires = entry.get("expires")
        if expires is None or str(expires).strip() == "":
            findings.append(f"{label}: omits `expires` — D-25 makes an ISO-8601 expiry mandatory")
        else:
            date = _parse_date(str(expires))
            if date is None:
                findings.append(f"{label}: `expires` {expires!r} is not an ISO-8601 date")
            elif date < today:
                days = (today - date).days
                findings.append(
                    f"{label}: LAPSED {days} day(s) ago (expires {date.isoformat()}) — "
                    "restate the compensating controls in a PR or close the exception (§6)"
                )
            elif (date - today).days <= WARN_DAYS:
                notices.append(
                    f"{label}: expires in {(date - today).days} day(s) — schedule review"
                )

        if not str(entry.get("approved_by") or "").strip():
            findings.append(
                f"{label}: no `approved_by` — an exception without a named approver "
                "is not one (AGENTS.md §1: approval lives in a dated record)"
            )
    return findings, notices


def main(argv: list[str] | None = None, today: _dt.date | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    path = pathlib.Path(args[0]) if args else GATES_PATH
    if not path.is_file():
        print(f"CANNOT-VERIFY: exception register not found: {path}", file=sys.stderr)
        return 2
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"CANNOT-VERIFY: cannot read {path}: {exc}", file=sys.stderr)
        return 2
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        print(f"CANNOT-VERIFY: {path} is not parseable YAML: {str(exc)[:120]}", file=sys.stderr)
        return 2
    if not isinstance(doc, dict):
        print(f"CANNOT-VERIFY: {path} did not parse to a mapping", file=sys.stderr)
        return 2
    exceptions = doc.get("exceptions")
    if not isinstance(exceptions, dict) or "active" not in exceptions:
        # Absent structure is NOT "no exceptions, all clear" — it means the register moved or
        # this is the wrong file, which is exactly what §3 says must never read as a pass.
        print(f"CANNOT-VERIFY: no `exceptions.active` list in {path}", file=sys.stderr)
        return 2
    active = exceptions.get("active")
    if not isinstance(active, list):
        print(f"CANNOT-VERIFY: `exceptions.active` is not a list in {path}", file=sys.stderr)
        return 2

    findings, notices = check(active, today or _dt.date.today())
    for notice in notices:
        print(f"notice: {notice}")
    for finding in findings:
        print(f"FINDING: {finding}")

    if findings:
        print(
            f"\nRESULT: {len(findings)} exception(s) lapsed, undated, unapproved or malformed "
            f"(register: {path.name}, {len(active)} active entries)"
        )
        return 1
    print(
        f"OK: {len(active)} active exception(s) are dated, approved and unexpired "
        f"(checked against {today or _dt.date.today().isoformat()})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
