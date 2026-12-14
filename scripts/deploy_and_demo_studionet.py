import json
import pathlib
import subprocess
import time
from datetime import datetime, timezone

import requests
from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contracts" / "covenant_watch.py"
OUT_PATH = ROOT / "deploy" / "studionet_deployment.json"
STUDIO_RPC = "https://studio.genlayer.com/api"


def _hex(h) -> str:
    s = h.hex() if isinstance(h, (bytes, bytearray)) else str(h)
    return s if s.startswith("0x") else f"0x{s}"


def _rpc(method: str, params: list) -> dict:
    for attempt in range(6):
        try:
            r = requests.post(STUDIO_RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=45)
            r.raise_for_status()
            return r.json()
        except Exception:
            if attempt == 5:
                raise
            time.sleep(3)
    raise RuntimeError("RPC unreachable")


def fund(address: str) -> None:
    _rpc("sim_fundAccount", [address, "5000000000000000000"])


def _verify_tx(tx_hex: str, label: str) -> dict:
    full = _rpc("eth_getTransactionByHash", [tx_hex]).get("result") or {}
    cd = full.get("consensus_data") or {}
    lr = (cd.get("leader_receipt") or [{}])[0]
    exec_res = lr.get("execution_result", "UNKNOWN")
    status = full.get("status_name") or full.get("status") or "FINALIZED"
    votes = cd.get("votes") or {}
    print(f"  [OK] {label}: tx={tx_hex} status={status} exec={exec_res} votes={votes}", flush=True)
    if exec_res != "SUCCESS":
        raise RuntimeError(f"Step {label} failed on-chain: exec={exec_res}, receipt={lr}")
    return {"label": label, "tx_hash": tx_hex, "status": str(status), "execution_result": exec_res, "votes": votes}


def send_write(client, addr: str, fn: str, args: list, label: str, value: int = 0) -> dict:
    try:
        est = client.estimate_transaction_fees_for_write(address=addr, function_name=fn, args=args, value=value)
        fees = {
            "distribution": est["distribution"],
            "feeValue": est["feeValue"],
            "messageAllocations": est.get("messageAllocations", []),
        }
    except Exception:
        est = client.estimate_transaction_fees()
        fees = {"distribution": est["distribution"], "feeValue": est["feeValue"]}
    tx = client.write_contract(address=addr, function_name=fn, args=args, value=value, fees=fees)
    tx_hex = _hex(tx)
    print(f"  sent {label}: {tx_hex}", flush=True)
    client.wait_for_transaction_receipt(transaction_hash=tx, wait_until="finalized", retries=90, interval=4000)
    res = _verify_tx(tx_hex, label)
    time.sleep(1.5)
    return res


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    base = f"https://raw.githubusercontent.com/khezzed/CovenantWatch/{sha}/fixtures"
    hosts = json.dumps(["raw.githubusercontent.com", "sec.gov"])
    covs = json.dumps([
        {"id": "COV-01", "type": "AFFIRMATIVE", "clause": "Maintain liquid reserve ratio >= 100% of outstanding principal."},
        {"id": "COV-02", "type": "NEGATIVE", "clause": "No unauthorized collateral rehypothecation or senior lien encumbrance."},
    ])

    issuer = create_account()
    holder = create_account()
    challenger = create_account()
    for a in (issuer, holder, challenger):
        fund(a.address)
    print(f"Actors: issuer={issuer.address} holder={holder.address} challenger={challenger.address}", flush=True)

    c_issuer = create_client(chain=studionet, endpoint=STUDIO_RPC, account=issuer)
    c_holder = create_client(chain=studionet, endpoint=STUDIO_RPC, account=holder)
    c_challenger = create_client(chain=studionet, endpoint=STUDIO_RPC, account=challenger)

    est = c_issuer.estimate_transaction_fees()
    deploy_tx = c_issuer.deploy_contract(
        code=CONTRACT_PATH.read_text(encoding="utf-8"),
        args=[],
        fees={"distribution": est["distribution"], "feeValue": est["feeValue"]},
    )
    deploy_rcpt = c_issuer.wait_for_transaction_receipt(transaction_hash=deploy_tx, wait_until="finalized", retries=90, interval=4000)
    addr = deploy_rcpt.get("data", {}).get("contract_address") or deploy_rcpt.get("contract_address") or deploy_rcpt.get("to_address")
    assert addr, f"Missing contract address: {deploy_rcpt}"
    txs = [_verify_tx(_hex(deploy_tx), "deploy CovenantWatch")]
    print(f"Deployed CovenantWatch at: {addr}", flush=True)

    # Scenario 1: Technical breach -> CURE_WINDOW -> Challenger payout -> Verified cure -> PERFORMING
    txs.append(send_write(c_issuer, addr, "register_facility", [
        "Meridian Treasury Trust", "MTT-2026-A", 10000, 10000, 7200, f"{base}/mtt_compliant_filing.txt", hosts, covs
    ], "register_facility #1 (MTT-2026-A)", value=100_000))
    txs.append(send_write(c_holder, addr, "subscribe_bondholder", [1, 10000], "subscribe_bondholder #1"))
    txs.append(send_write(c_challenger, addr, "file_breach_notice", [
        1, "COV-01", f"{base}/mtt_technical_breach.txt",
        "Temporary liquid reserve ratio shortfall to 96.4% below 100.0% floor."
    ], "file_breach_notice #1 (technical breach)", value=2_000))
    txs.append(send_write(c_challenger, addr, "adjudicate_breach", [1], "adjudicate_breach #1 (live LLM -> TECHNICAL_BREACH)"))
    txs.append(send_write(c_challenger, addr, "claim_payout", [], "claim_payout (challenger penalty + bond)"))
    txs.append(send_write(c_issuer, addr, "submit_cure_proof", [
        1, f"{base}/mtt_cure_verified.txt", "Collateral restored to 104.2% above 100% floor."
    ], "submit_cure_proof #1 (live LLM -> CURE_VERIFIED)"))

    # Scenario 2: Material default -> ACCELERATED_DEFAULT -> Pro-rata bondholder recovery + withdrawal
    txs.append(send_write(c_issuer, addr, "register_facility", [
        "Solstice Credit Vehicle", "SCV-2026-B", 10000, 10000, 7200, f"{base}/mtt_compliant_filing.txt", hosts, covs
    ], "register_facility #2 (SCV-2026-B)", value=100_000))
    txs.append(send_write(c_holder, addr, "subscribe_bondholder", [2, 10000], "subscribe_bondholder #2"))
    txs.append(send_write(c_challenger, addr, "file_breach_notice", [
        2, "COV-02", f"{base}/scv_material_default.txt",
        "Missed senior coupon payment and unauthorized senior lien encumbrance."
    ], "file_breach_notice #2 (material default)", value=2_000))
    txs.append(send_write(c_challenger, addr, "adjudicate_breach", [2], "adjudicate_breach #2 (live LLM -> MATERIAL_DEFAULT)"))
    txs.append(send_write(c_holder, addr, "claim_recovery", [2], "claim_recovery #2 (pro-rata allocation)"))
    txs.append(send_write(c_holder, addr, "claim_payout", [], "claim_payout (bondholder recovery emit_transfer)"))

    fac1 = json.loads(c_issuer.read_contract(address=addr, function_name="get_facility", args=[1]))
    fac2 = json.loads(c_issuer.read_contract(address=addr, function_name="get_facility", args=[2]))
    n1 = json.loads(c_issuer.read_contract(address=addr, function_name="get_notice", args=[1]))
    n2 = json.loads(c_issuer.read_contract(address=addr, function_name="get_notice", args=[2]))
    acc = json.loads(c_issuer.read_contract(address=addr, function_name="get_accounting", args=[]))
    bal_hex = _rpc("eth_getBalance", [addr, "latest"]).get("result", "0x0")
    live_bal = int(bal_hex, 16)
    acc["live_eth_getBalance_wei"] = live_bal
    acc["balance_matches_liabilities"] = live_bal == acc["net_liabilities_wei"]

    assert fac1["status"] == "PERFORMING" and fac1["cure_count"] == 1, f"Unexpected fac1: {fac1}"
    assert fac2["status"] == "ACCELERATED_DEFAULT", f"Unexpected fac2: {fac2}"
    assert n1["verdict"] == "TECHNICAL_BREACH", f"Unexpected n1: {n1}"
    assert n2["verdict"] == "MATERIAL_DEFAULT", f"Unexpected n2: {n2}"
    assert acc["conservation_ok"] is True and acc["balance_matches_liabilities"] is True, f"Accounting mismatch: {acc}"

    proof = {
        "contract_name": "CovenantWatch",
        "network": "GenLayer StudioNet",
        "rpc_url": STUDIO_RPC,
        "explorer_url": f"https://explorer-studio.genlayer.com/address/{addr}",
        "contract_address": addr,
        "fixture_commit": sha,
        "actors": {"issuer": issuer.address, "bondholder": holder.address, "challenger": challenger.address},
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "transactions": txs,
        "final_state": {"facility_1": fac1, "facility_2": fac2, "notice_1": n1, "notice_2": n2, "accounting": acc},
    }
    OUT_PATH.write_text(json.dumps(proof, indent=2), encoding="utf-8")
    print(f"ALL ASSERTIONS PASSED! Saved proof to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
