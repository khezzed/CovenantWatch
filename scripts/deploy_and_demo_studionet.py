import json
import pathlib
import time
from datetime import datetime, timezone

import requests
from genlayer_py import create_account, create_client
from genlayer_py.chains import studionet

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contracts" / "covenant_watch.py"
OUT_PATH = ROOT / "deploy" / "studionet_deployment.json"
STUDIO_RPC = "https://studio.genlayer.com/api"
EVIDENCE_URL = "https://www.rfc-editor.org/rfc/rfc2119.txt"


def _hex(h) -> str:
    s = h.hex() if isinstance(h, (bytes, bytearray)) else str(h)
    return s if s.startswith("0x") else f"0x{s}"


def fund(address: str) -> None:
    requests.post(
        STUDIO_RPC,
        json={"jsonrpc": "2.0", "id": 1, "method": "sim_fundAccount", "params": [address, "1000000000000000000"]},
        timeout=30,
    )


def wait_tx(client, tx_hash, label: str):
    print(f"  waiting for {label}: {_hex(tx_hash)}", flush=True)
    receipt = client.wait_for_transaction_receipt(
        transaction_hash=tx_hash,
        wait_until="finalized",
        retries=60,
        interval=4000,
    )
    print(f"  {label} -> status={receipt.get('status_name', receipt.get('status'))}", flush=True)
    return receipt


def get_fees(client) -> dict:
    est = client.estimate_transaction_fees()
    return {"distribution": est["distribution"], "feeValue": est["feeValue"]}


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    account = create_account()
    print(f"Deployer: {account.address}", flush=True)
    fund(account.address)

    client = create_client(chain=studionet, endpoint=STUDIO_RPC, account=account)
    code = CONTRACT_PATH.read_text(encoding="utf-8")

    deploy_tx = client.deploy_contract(code=code, args=[], fees=get_fees(client))
    deploy_rcpt = wait_tx(client, deploy_tx, "deploy CovenantWatch")
    contract_addr = (
        deploy_rcpt.get("data", {}).get("contract_address")
        or deploy_rcpt.get("contract_address")
        or deploy_rcpt.get("to_address")
    )
    assert contract_addr, f"Missing contract address in receipt: {deploy_rcpt}"
    print(f"Deployed CovenantWatch at: {contract_addr}", flush=True)

    covenants = json.dumps([
        {"id": "COV-01", "type": "AFFIRMATIVE", "clause": "Maintain minimum liquid reserve ratio >= 100% of outstanding principal."},
        {"id": "COV-02", "type": "NEGATIVE", "clause": "No unannounced collateral rehypothecation or senior lien encumbrance."},
    ])
    tx1 = client.write_contract(
        address=contract_addr,
        function_name="register_facility",
        args=["Meridian Treasury Trust", "MTT-2026-A", 10000, 50000, 10000, EVIDENCE_URL, covenants],
        fees=get_fees(client),
    )
    wait_tx(client, tx1, "register_facility")

    tx2 = client.write_contract(
        address=contract_addr,
        function_name="subscribe_bondholder",
        args=[1, 4000],
        fees=get_fees(client),
    )
    wait_tx(client, tx2, "subscribe_bondholder")

    tx3 = client.write_contract(
        address=contract_addr,
        function_name="file_breach_notice",
        args=[1, "COV-01", EVIDENCE_URL, "Alleged reserve ratio shortfall below 100% floor in public filing.", 250],
        fees=get_fees(client),
    )
    wait_tx(client, tx3, "file_breach_notice")

    tx4 = client.write_contract(
        address=contract_addr,
        function_name="adjudicate_breach",
        args=[1],
        fees=get_fees(client),
    )
    wait_tx(client, tx4, "adjudicate_breach (live web + LLM consensus)")

    fac_json = client.read_contract(address=contract_addr, function_name="get_facility", args=[1])
    notice_json = client.read_contract(address=contract_addr, function_name="get_notice", args=[1])
    stats_json = client.read_contract(address=contract_addr, function_name="get_protocol_stats", args=[])

    result = {
        "contract_name": "CovenantWatch",
        "network": "GenLayer StudioNet",
        "rpc": STUDIO_RPC,
        "contract_address": contract_addr,
        "deployer": account.address,
        "deployed_at": datetime.now(timezone.utc).isoformat(),
        "transactions": {
            "deploy": _hex(deploy_tx),
            "register_facility": _hex(tx1),
            "subscribe_bondholder": _hex(tx2),
            "file_breach_notice": _hex(tx3),
            "adjudicate_breach": _hex(tx4),
        },
        "final_state": {
            "facility_1": json.loads(fac_json) if isinstance(fac_json, str) else fac_json,
            "notice_1": json.loads(notice_json) if isinstance(notice_json, str) else notice_json,
            "protocol_stats": json.loads(stats_json) if isinstance(stats_json, str) else stats_json,
        },
    }
    OUT_PATH.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Saved live deployment proof to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
