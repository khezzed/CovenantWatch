# CovenantWatch — Autonomous Bond & DeFi Debt Covenant Adjudicator

**CovenantWatch** is a GenLayer Intelligent Contract that automates ongoing credit covenant monitoring, cure-window enforcement, and pro-rata bondholder recovery for on-chain debt facilities and tokenized credit pools.

Instead of relying on centralized trustees or opaque off-chain agents to determine whether a borrower violated an affirmative or negative covenant, CovenantWatch fetches live public filings/disclosures via `gl.nondet.web.get`, runs prompt-injection-hardened LLM consensus adjudication via `gl.vm.run_nondet`, enforces deterministic cure windows, and settles pro-rata recoveries directly from collateral pools.

## Live GenLayer StudioNet Deployment

- **Network:** GenLayer StudioNet (`https://studio.genlayer.com/api`)
- **Contract Address:** [`0xC7Ab11aD3614ca427014319b9769ef525797Ac05`](https://explorer-studio.genlayer.com/address/0xC7Ab11aD3614ca427014319b9769ef525797Ac05)
- **Deployer:** `0xDdfC27CdE19067bB9B65419EDAc016faCe9F6d34`
- **Verified Transactions:**
  - Deploy: `0x4f0ff5f6fc229f2ccb9f6b4546dd5b0120e7d8307989a5cc8f10b1e7ec9ba011`
  - `register_facility`: `0x3da80beac6f8bbd17cbff3e70da128c5f7fa320cc6230f2a535ccb472fbb7daa`
  - `subscribe_bondholder`: `0x3b37ae5db3f4d97f51a769c3c1e9cae1b67bea871e972d071e7c6fcb6d94a8a0`
  - `file_breach_notice`: `0x1501bc480947c11b1b315dfbd3da8acdcbedf24cb8806f890c76cc8a7d27ce79`
  - `adjudicate_breach` (live web + LLM consensus): `0xfcab50f18a5530cb49c4fec1de4102ab5d4395d50be1e8674f2b1b8c9c3679d2`

Full deployment proof is stored in [`deploy/studionet_deployment.json`](deploy/studionet_deployment.json).

## Architecture & State Machine

```
PERFORMING ──(TECHNICAL_BREACH)──▶ CURE_WINDOW ──(submit_cure_proof)──▶ PERFORMING
     │                                  │
     │ (MATERIAL_DEFAULT)               │ (cure deadline expires / escalate_default)
     ▼                                  ▼
           ACCELERATED_DEFAULT ──▶ claim_recovery (pro-rata bondholder payout)
```

### Core Methods
- `register_facility(...)` — Registers a debt facility with collateral pool, reserve floor (bps), disclosure URL, and JSON-encoded affirmative/negative covenant clauses.
- `subscribe_bondholder(facility_id, units)` — Records bondholder principal participation up to facility cap.
- `file_breach_notice(facility_id, covenant_id, evidence_url, allegation_summary, challenge_bond)` — Opens a bonded breach challenge against a specific covenant.
- `adjudicate_breach(notice_id)` — Fetches the live evidence URL, extracts a keyword-targeted SHA-256-hashed slice, and reaches multi-validator LLM consensus across 4 verdicts: `COMPLIANT`, `TECHNICAL_BREACH`, `MATERIAL_DEFAULT`, `UNVERIFIABLE_SOURCE`.
- `submit_cure_proof(facility_id, cure_url)` — Allows an issuer in `CURE_WINDOW` to prove remediation via live web + LLM consensus before the deadline.
- `escalate_default(facility_id)` / `claim_recovery(facility_id)` — Triggers acceleration if an uncured breach expires and distributes pro-rata collateral recovery to bondholders.

## Local Testing & Verification

```bash
# Validate contract for GenVM v0.4.0
genvm-lint check contracts/covenant_watch.py

# Run deterministic unit test suite (6/6 passing)
pytest tests/ -q

# Deploy & run live end-to-end demo on GenLayer StudioNet
python scripts/deploy_and_demo_studionet.py
```
