"""Negative controls for scripts/check_exception_lapse.py.

AGENTS.md §7: a gate that has never been shown to fail is a hypothesis. Every case
below asserts a specific verdict on a synthetic register fragment, and two assert the
gate does NOT fire where firing would be noise (a near-expiry notice, and an explicitly
empty active list). The subject of this fixture is `check_exception_lapse`, named in the
module path so the D-80 R1b substance rule is satisfied — a placeholder could not pass it.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
from pathlib import Path
from typing import Any

import yaml

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_exception_lapse.py"
REPO_ROOT = SCRIPT.parent.parent
REAL_REGISTER = REPO_ROOT / "policy" / "compliance-gates.yml"
TODAY = dt.date(2026, 11, 21)


def _gate() -> Any:
    spec = importlib.util.spec_from_file_location("check_exception_lapse", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _register(tmp_path: Path, entries: object) -> Path:
    path = tmp_path / "compliance-gates.yml"
    path.write_text(yaml.safe_dump({"exceptions": {"active": entries}}), encoding="utf-8")
    return path


# --- exit 0: a clean, dated, approved, unexpired register ---


def test_clean_entry_is_a_pass() -> None:
    mod = _gate()
    findings, notices = mod.check(
        [{"id": "x", "expires": "2027-02-19", "approved_by": "Operator"}], TODAY
    )
    assert findings == [], findings
    assert notices == [], notices


# --- exit 1: the defect class this gate exists to catch ---


def test_lapsed_entry_is_a_finding() -> None:
    mod = _gate()
    findings, _ = mod.check(
        [{"id": "D-58-example", "expires": "2026-11-16", "approved_by": "Operator"}], TODAY
    )
    assert any("LAPSED" in f and "5 day" in f for f in findings), findings


def test_missing_expiry_is_a_finding() -> None:
    mod = _gate()
    findings, _ = mod.check([{"id": "x", "approved_by": "Operator"}], TODAY)
    assert any("omits `expires`" in f for f in findings), findings


def test_unparseable_expiry_is_a_finding() -> None:
    mod = _gate()
    findings, _ = mod.check(
        [{"id": "x", "expires": "next quarter-ish", "approved_by": "Operator"}], TODAY
    )
    assert any("not an ISO-8601 date" in f for f in findings), findings


def test_missing_approver_is_a_finding() -> None:
    """AGENTS.md §1: an exception with no named approver is not an approval."""
    mod = _gate()
    findings, _ = mod.check([{"id": "x", "expires": "2027-02-19"}], TODAY)
    assert any("no `approved_by`" in f for f in findings), findings


def test_non_mapping_entry_is_a_finding() -> None:
    mod = _gate()
    findings, _ = mod.check(["just a string"], TODAY)
    assert any("not a mapping" in f for f in findings), findings


# --- non-vacuity: it must NOT fire on things that are not lapses ---


def test_near_expiry_is_a_notice_not_a_finding() -> None:
    mod = _gate()
    findings, notices = mod.check(
        [{"id": "x", "expires": "2026-12-01", "approved_by": "Operator"}], TODAY
    )
    assert findings == [], findings
    assert any("expires in" in n for n in notices), notices


def test_empty_active_list_is_a_pass_not_a_cannot_verify(tmp_path: Path) -> None:
    """An explicitly empty register is a valid 'no exceptions' state — distinct from a
    missing `exceptions.active` key, which is a structural surprise (exit 2 below)."""
    mod = _gate()
    path = _register(tmp_path, [])
    assert mod.main([str(path)], TODAY) == 0
    findings, notices = mod.check([], TODAY)
    assert findings == [] and notices == []


# --- exit 2: could-not-verify, never a silent pass (AGENTS.md §3) ---


def test_missing_file_is_cannot_verify(tmp_path: Path) -> None:
    mod = _gate()
    assert mod.main([str(tmp_path / "absent.yml")], TODAY) == 2


def test_unparseable_yaml_is_cannot_verify(tmp_path: Path) -> None:
    mod = _gate()
    bad = tmp_path / "gates.yml"
    bad.write_text("exceptions: {active: [unclosed", encoding="utf-8")
    assert mod.main([str(bad)], TODAY) == 2


def test_no_exceptions_key_is_cannot_verify(tmp_path: Path) -> None:
    mod = _gate()
    path = tmp_path / "gates.yml"
    path.write_text(yaml.safe_dump({"gates": {}}), encoding="utf-8")
    assert mod.main([str(path)], TODAY) == 2


def test_clean_register_file_exits_zero(tmp_path: Path) -> None:
    mod = _gate()
    path = _register(tmp_path, [{"id": "ok", "expires": "2027-02-19", "approved_by": "Operator"}])
    assert mod.main([str(path)], TODAY) == 0


def test_lapsed_register_file_exits_one(tmp_path: Path) -> None:
    mod = _gate()
    path = _register(tmp_path, [{"id": "bad", "expires": "2026-01-01", "approved_by": "Operator"}])
    assert mod.main([str(path)], TODAY) == 1


# --- the gate parses the real register without crashing ---


def test_real_register_yields_a_verdict_not_a_crash() -> None:
    """The gate must read the real register and return a decision (0 clean or 1 lapse), never 2.
    Exit 2 here means the register's structure moved out from under the gate — the dead-pointer
    class D-80 records. Lapse DETECTION is proven by the synthetic cases above, so this test does
    NOT hard-code 'a lapse exists': that fact is transient. D-58 was renewed on 2026-11-21, after
    which the real register is clean and main returns 0; a test asserting a lapse would then fail
    on healthy data, which is the mistake of encoding a passing-day observation as an invariant."""
    mod = _gate()
    verdict = mod.main([str(REAL_REGISTER)], TODAY)
    assert verdict in (0, 1), (
        f"real register must parse to a verdict, got {verdict} (could-not-verify)"
    )
    doc = yaml.safe_load(REAL_REGISTER.read_text(encoding="utf-8"))
    entries = doc["exceptions"]["active"]
    assert isinstance(entries, list) and entries, "register must expose a non-empty active list"
