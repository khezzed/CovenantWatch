# CovenantWatch — Autonomous Bond & DeFi Debt Covenant Trustee Escrow

**CovenantWatch** is a GenLayer Intelligent Contract (`# v0.4.0`) that enforces affirmative and negative debt covenants with real native GEN collateral escrow (`@gl.public.write.payable`), timestamp-enforced cure windows, prompt-injection-isolated web + LLM consensus adjudication, pro-rata bondholder recovery snapshots, and Checks-Effects-Interactions pull withdrawals (`claim_payout()` via `gl.chain.Account(caller).emit_transfer(...)`).

## Live GenLayer StudioNet Proof

- **Network:** GenLayer StudioNet (`https://studio.genlayer.com/api`)
- **Contract Address:** [`0xb316A84EA08F3E4ABE8C93FDc9c5e1FDb4E08e00`](https://explorer-studio.genlayer.com/address/0xb316A84EA08F3E4ABE8C93FDc9c5e1FDb4E08e00)
- **Live Escrow Conservation Proof:**
  - `total_deposited_wei`: `204,000` (`100,000` + `100,000` collateral + `4,000` challenge bonds)
  - `locked_wei`: `95,000` | `claimable_pool_wei`: `12,000` | `withdrawn_wei`: `97,000`
  - `live_eth_getBalance_wei`: **`107,000`** == `net_liabilities_wei` (`107,000`) — `conservation_ok: true`, `balance_matches_liabilities: true`
- **Verified Live StudioNet Scenarios (13/13 FINALIZED, SUCCESS, unanimous validator agreement):**
  1. **Facility #1 (`MTT-2026-A`) — Technical Breach → Cure Window → Challenger Payout → Verified Cure:**
     - `adjudicate_breach(1)` (`0x0435458a1ed51995269c1c51e2674997a6dce3ca66de9375b28b179ed26ef1fb`) → `TECHNICAL_BREACH` (5% penalty + bond = `7,000 wei` credited to challenger; status → `CURE_WINDOW`)
     - `claim_payout()` (`0x74053f2eafccdff0018065144e33051f055fbf76b821e38d2f9304bc61223ede`) → `7,000 wei` native GEN withdrawn via `emit_transfer`
     - `submit_cure_proof(1, ...)` (`0x19340500eaed63d7acf36842a1324b62119905a37e429ca9e9629c1d1f7ce354`) → `CURE_VERIFIED` (restored to `PERFORMING`)
  2. **Facility #2 (`SCV-2026-B`) — Material Default → Accelerated Default → Pro-Rata Recovery:**
     - `adjudicate_breach(2)` (`0x88ff865810e143583d392e2abdec2cdfbc6474fd370b372ed7041bfccb9430dc`) → `MATERIAL_DEFAULT` (`10%` whistleblower bounty; `90,000 wei` recovery pool snapshot frozen)
     - `claim_recovery(2)` (`0x6a6448050d3babe2063e264003bebef69a5f4e31cbf65ac7194ad7f1d3255fa5`) → `90,000 wei` allocated to bondholder
     - `claim_payout()` (`0x40e14b4c6505387f002ea1784210de6b6b3dc5d5d47bd685f408d45927fda6cb`) → `90,000 wei` native GEN withdrawn via `emit_transfer`

Full transaction hashes, verbatim quotes, and validator vote maps are recorded in [`deploy/studionet_deployment.json`](deploy/studionet_deployment.json).

## State Machine & Security Model

```
PERFORMING ──(TECHNICAL_BREACH)──▶ CURE_WINDOW ──(submit_cure_proof <= deadline)──▶ PERFORMING
     │                                  │                                                │
     │ (MATERIAL_DEFAULT)               │ (escalate_default > deadline OR CURE_FAILED)   │ (redeem_facility)
     ▼                                  ▼                                                ▼
           ACCELERATED_DEFAULT ──▶ claim_recovery ──▶ claim_payout()                 REDEEMED
```

### Security Hardening
- **Host Allowlist Enforcement:** Every facility pins `allowed_hosts_json` from an approved set (`sec.gov`, `raw.githubusercontent.com`, `gist.githubusercontent.com`, `arweave.net`, `ipfs.io`), blocking spoofed evidence servers.
- **Strict Verbatim-Quote Grounding:** Positive breach/cure verdicts require an exact verbatim substring (`>= 15` chars) verified in both leader and validator fetched text; hallucinated quotes automatically downgrade to `UNVERIFIABLE_SOURCE` (refunding the bond cleanly).
- **Transient HTTP Safety:** Upstream HTTP `429`/`5xx` outages revert with `[TRANSIENT]` so honest notices remain retryable instead of forfeiting bonds.
- **Terminal-State Guard:** Pending notices adjudicated after another notice triggers `ACCELERATED_DEFAULT` cleanly refund their bond without corrupting terminal facility state.
- **Native GEN Conservation Invariant:** Every state mutation asserts `total_deposited_wei == locked_wei + claimable_pool_wei + withdrawn_wei`.

### Public Methods (9 write, 4 view)
- `register_facility(issuer_name, facility_code, principal_units, reserve_floor_bps, cure_window_seconds, disclosure_url, allowed_hosts_json, covenants_json)` *(payable)*
- `subscribe_bondholder(facility_id, units)`
- `file_breach_notice(facility_id, covenant_id, evidence_url, allegation_summary)` *(payable)*
- `adjudicate_breach(notice_id)`
- `submit_cure_proof(facility_id, cure_url, cure_notes)`
- `escalate_default(facility_id)`
- `redeem_facility(facility_id)`
- `claim_recovery(facility_id)`
- `claim_payout()`
- Views: `get_facility(facility_id)`, `get_notice(notice_id)`, `get_claimable(account_hex)`, `get_accounting()`

## Local Setup & Testing

```bash
pip install -r requirements.txt

# Run full contract-level test suite (5/5 passing: lifecycle, cure expiry, pro-rata recovery, security guards)
pytest tests/ -q

# Validate GenVM v0.4.0 contract load & method table
# (Note: older genvm-lint AST rules warn on @gl.storage.allow while v0.4.0 runtime validation passes)
genvm-lint check contracts/covenant_watch.py

# Re-run live StudioNet multi-scenario proof
python scripts/deploy_and_demo_studionet.py
```
