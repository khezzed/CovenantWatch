import json
import pathlib
import sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "contracts"))

import genlayer as gl  # noqa: E402
from genlayer.types import Address  # noqa: E402
import covenant_watch as cw  # noqa: E402

ISSUER = Address("0x" + "11" * 20)
HOLDER_A = Address("0x" + "22" * 20)
HOLDER_B = Address("0x" + "33" * 20)
CHALLENGER = Address("0x" + "44" * 20)

HOSTS = json.dumps(["raw.githubusercontent.com", "sec.gov"])
COVS = json.dumps([
    {"id": "COV-01", "type": "AFFIRMATIVE", "clause": "Maintain liquid reserve ratio >= 100% of principal."},
    {"id": "COV-02", "type": "NEGATIVE", "clause": "No unauthorized collateral rehypothecation or senior lien."},
])


class _Resp:
    def __init__(self, status: int, text: str):
        self.status = status
        self.body = text.encode("utf-8")


def _new_contract() -> cw.CovenantWatch:
    gl.chain.emitted_transfers.clear()
    gl.message.timestamp = 1797260000
    gl.message.value = 0
    gl.message.sender_address = ISSUER
    c = cw.CovenantWatch()
    c.facilities = gl.storage.TreeMap()
    c.notices = gl.storage.TreeMap()
    c.bondholder_units = gl.storage.TreeMap()
    c.recovery_claimed = gl.storage.TreeMap()
    c.claimable_wei = gl.storage.TreeMap()
    c.used_evidence_keys = gl.storage.TreeMap()
    c.facility_ids = gl.storage.DynArray()
    return c


def _register_default(c: cw.CovenantWatch, collateral: int = 100_000) -> int:
    gl.message.sender_address = ISSUER
    gl.message.value = collateral
    return c.register_facility(
        "Meridian Treasury Trust",
        "MTT-2026-A",
        10_000,
        10_000,
        3600,
        "https://raw.githubusercontent.com/khezzed/CovenantWatch/main/fixtures/mtt_compliant_filing.txt",
        HOSTS,
        COVS,
    )


def test_technical_breach_cure_verified_and_redeem(monkeypatch):
    c = _new_contract()
    fid = _register_default(c, 100_000)

    gl.message.sender_address = CHALLENGER
    gl.message.value = 2_000
    nid = c.file_breach_notice(
        fid,
        "COV-01",
        "https://raw.githubusercontent.com/khezzed/CovenantWatch/main/fixtures/mtt_technical_breach.txt",
        "Reserve ratio dropped to 96.4% below 100% floor.",
    )

    doc = "Verified Liquid Reserve Ratio stood at 96.4% against the contractual 100.0% minimum floor."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "verdict": cw.VERDICT_TECHNICAL_BREACH,
            "quote": "Liquid Reserve Ratio stood at 96.4% against the contractual 100.0% minimum floor.",
        }),
    )

    out = json.loads(c.adjudicate_breach(nid))
    assert out["verdict"] == cw.VERDICT_TECHNICAL_BREACH
    assert out["facility_status"] == cw.FACILITY_CURE_WINDOW
    assert out["payout_wei"] == 2_000 + 5_000  # bond + 5% penalty

    # Challenger withdraws payout via CEI emit_transfer
    gl.message.sender_address = CHALLENGER
    assert c.claim_payout() == 7_000
    assert gl.chain.emitted_transfers[-1] == (CHALLENGER.as_hex.lower(), 7_000)

    # Issuer submits verified cure within deadline
    gl.message.sender_address = ISSUER
    cure_doc = "Independent audit confirms the Liquid Reserve Ratio has been restored to 104.2%."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, cure_doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "cure": cw.CURE_VERIFIED,
            "quote": "Liquid Reserve Ratio has been restored to 104.2%.",
        }),
    )
    cure_out = json.loads(
        c.submit_cure_proof(
            fid,
            "https://raw.githubusercontent.com/khezzed/CovenantWatch/main/fixtures/mtt_cure_verified.txt",
            "Collateral restored to 104.2%",
        )
    )
    assert cure_out["status"] == cw.FACILITY_PERFORMING

    # Issuer redeems facility and withdraws remaining 95,000 collateral
    assert c.redeem_facility(fid) == 95_000
    assert c.claim_payout() == 95_000
    acc = json.loads(c.get_accounting())
    assert acc["conservation_ok"] is True
    assert acc["locked_wei"] == 0
    assert acc["claimable_pool_wei"] == 0
    assert acc["withdrawn_wei"] == 102_000


def test_cure_expiry_escalation_and_pro_rata_recovery(monkeypatch):
    c = _new_contract()
    fid = _register_default(c, 100_000)

    # Bondholder subscriptions: 25% Holder A, 75% Holder B
    gl.message.sender_address = HOLDER_A
    c.subscribe_bondholder(fid, 2_500)
    gl.message.sender_address = HOLDER_B
    c.subscribe_bondholder(fid, 7_500)

    # Trigger technical breach -> CURE_WINDOW (95,000 remaining collateral)
    gl.message.sender_address = CHALLENGER
    gl.message.value = 1_000
    nid = c.file_breach_notice(
        fid,
        "COV-01",
        "https://raw.githubusercontent.com/khezzed/CovenantWatch/main/fixtures/mtt_technical_breach.txt",
        "Reserve shortfall below floor.",
    )
    doc = "Verified Liquid Reserve Ratio stood at 96.4% against the contractual 100.0% minimum floor."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "verdict": cw.VERDICT_TECHNICAL_BREACH,
            "quote": "Liquid Reserve Ratio stood at 96.4%",
        }),
    )
    c.adjudicate_breach(nid)

    # Cannot escalate before deadline
    with pytest.raises(gl.vm.UserError):
        c.escalate_default(fid)

    # Advance past cure_deadline_ts -> escalate_default works, submit_cure_proof rejected
    gl.message.timestamp += 3601
    gl.message.sender_address = ISSUER
    with pytest.raises(gl.vm.UserError):
        c.submit_cure_proof(fid, "https://sec.gov/late-cure.txt", "Too late")

    esc = json.loads(c.escalate_default(fid))
    assert esc["status"] == cw.FACILITY_ACCELERATED_DEFAULT

    # Exact pro-rata recoveries: 25% of 95,000 = 23,750; 75% of 95,000 = 71,250
    gl.message.sender_address = HOLDER_A
    assert c.claim_recovery(fid) == 23_750
    assert c.claim_payout() == 23_750
    with pytest.raises(gl.vm.UserError):
        c.claim_recovery(fid)  # No double claim

    gl.message.sender_address = HOLDER_B
    assert c.claim_recovery(fid) == 71_250
    assert c.claim_payout() == 71_250

    acc = json.loads(c.get_accounting())
    assert acc["conservation_ok"] is True
    assert acc["locked_wei"] == 0


def test_post_default_pending_notice_refunds_without_corrupting_status(monkeypatch):
    c = _new_contract()
    fid = _register_default(c, 50_000)

    gl.message.sender_address = CHALLENGER
    gl.message.value = 1_500
    nid1 = c.file_breach_notice(fid, "COV-02", "https://sec.gov/default.txt", "Missed senior coupon payment.")
    nid2 = c.file_breach_notice(fid, "COV-01", "https://sec.gov/tech.txt", "Secondary technical breach.")

    doc = "Borrower missed senior coupon payment and entered insolvency restructuring."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "verdict": cw.VERDICT_MATERIAL_DEFAULT,
            "quote": "missed senior coupon payment and entered insolvency",
        }),
    )
    out1 = json.loads(c.adjudicate_breach(nid1))
    assert out1["facility_status"] == cw.FACILITY_ACCELERATED_DEFAULT

    # Notice #2 must cleanly REFUND bond and NOT revert facility back to CURE_WINDOW!
    out2 = json.loads(c.adjudicate_breach(nid2))
    assert out2["status"] == cw.NOTICE_REFUNDED
    assert out2["facility_status"] == cw.FACILITY_ACCELERATED_DEFAULT
    assert out2["payout_wei"] == 1_500
    assert json.loads(c.get_accounting())["conservation_ok"] is True


def test_hallucinated_quote_downgrades_and_refunds_unverifiable(monkeypatch):
    c = _new_contract()
    fid = _register_default(c, 50_000)

    gl.message.sender_address = CHALLENGER
    gl.message.value = 1_000
    nid = c.file_breach_notice(fid, "COV-01", "https://sec.gov/filing.txt", "Alleged reserve drop.")

    doc = "Meridian Treasury Trust routine filing with normal balances and zero issues."
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(200, doc))
    # LLM hallucinates a quote that does NOT exist in the document -> MUST downgrade to UNVERIFIABLE_SOURCE
    monkeypatch.setattr(
        gl.nondet,
        "exec_prompt",
        lambda _p, response_format="json": json.dumps({
            "verdict": cw.VERDICT_MATERIAL_DEFAULT,
            "quote": "FABRICATED QUOTE NOT IN DOCUMENT AT ALL",
        }),
    )

    out = json.loads(c.adjudicate_breach(nid))
    assert out["verdict"] == cw.VERDICT_UNVERIFIABLE
    assert out["facility_status"] == cw.FACILITY_PERFORMING
    assert out["payout_wei"] == 1_000  # Unverifiable refunds bond cleanly


def test_transient_http_reverts_and_guards_block_spoofing(monkeypatch):
    c = _new_contract()
    fid = _register_default(c, 50_000)

    # Disallowed host rejected
    gl.message.sender_address = CHALLENGER
    gl.message.value = 1_000
    with pytest.raises(gl.vm.UserError, match="not in facility allowed_hosts"):
        c.file_breach_notice(fid, "COV-01", "https://evil-attacker.com/fake.txt", "Spoofed breach filing.")

    # Unknown covenant ID rejected
    with pytest.raises(gl.vm.UserError, match="Unknown covenant_id"):
        c.file_breach_notice(fid, "FAKE-99", "https://sec.gov/x.txt", "Bad covenant id test.")

    # Valid notice -> transient HTTP 503 reverts cleanly without consuming notice or stealing bond
    nid = c.file_breach_notice(fid, "COV-01", "https://sec.gov/temp.txt", "Valid reserve notice.")
    monkeypatch.setattr(gl.nondet.web, "get", lambda _u: _Resp(503, "Service Unavailable"))
    with pytest.raises(gl.vm.UserError, match="TRANSIENT"):
        c.adjudicate_breach(nid)
    assert json.loads(c.get_notice(nid))["status"] == cw.NOTICE_PENDING
