"""
Exact record lookups for a claim, read straight from the CSV files.

The vector search finds records that are *similar* to the claim, so it can return
another customer's policy. Anything that must be exact (whose policy it is, and
whether the amount is within the limit) is worked out here in plain Python.
"""
import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.utils.config import config
from app.utils.logger import logger


def _rows(file_name: str) -> List[Dict[str, str]]:
    path = Path(config.data_dir) / file_name
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _same(a: Any, b: Any) -> bool:
    return str(a or "").strip().lower() == str(b or "").strip().lower()


def _to_amount(value: Any) -> Optional[float]:
    """Accept 14500, 14500.0, "14,500" or "$14,500"."""
    try:
        return float(str(value).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


def get_claim_facts(policy_holder: Any, vendor_name: Any, claim_amount: Any) -> Dict[str, Any]:
    """Look up this policyholder's policy and history, and the shop, and check the limit."""
    policies = [r for r in _rows("policies.csv") if _same(r["policyholder_id"], policy_holder)]
    history = [r for r in _rows("claim_history.csv") if _same(r["policyholder_id"], policy_holder)]
    shop = next((r for r in _rows("repair_shops.csv") if _same(r["name"], vendor_name)), None)

    policy = policies[0] if len(policies) == 1 else None
    amount = _to_amount(claim_amount)
    within_limit = None
    if policy and amount is not None:
        within_limit = amount <= float(policy["coverage_limit"])

    lines = []
    if policy:
        lines.append(
            f"- Policy: {policy['policy_id']}, belonging to {policy['policyholder_id']}. "
            f"{policy['coverage_type']} coverage on a {policy['vehicle']}, started {policy['start_date']}."
        )
        lines.append(
            f"- Coverage limit: ${float(policy['coverage_limit']):,.0f}. "
            f"Deductible: ${float(policy['deductible']):,.0f}."
        )
    else:
        found = "no policy" if not policies else f"{len(policies)} policies"
        lines.append(f"- Policy: {found} found for policyholder '{policy_holder}', so coverage cannot be confirmed.")

    if within_limit is True:
        lines.append(f"- Limit check: ${amount:,.2f} is WITHIN the coverage limit.")
    elif within_limit is False:
        lines.append(f"- Limit check: ${amount:,.2f} is OVER the coverage limit.")
    else:
        lines.append("- Limit check: could not be done.")

    if history:
        total = sum(float(r["amount"]) for r in history)
        detail = "; ".join(f"{r['claim_id']} {r['date']} ${float(r['amount']):,.0f} {r['status']}" for r in history)
        lines.append(f"- Past claims: {len(history)}, totaling ${total:,.0f} ({detail}).")
    else:
        lines.append("- Past claims: none on record.")

    if shop:
        verified = "verified" if _same(shop["verified"], "true") else "NOT verified"
        lines.append(
            f"- Repair shop: {shop['name']}, rating {shop['rating']}, {verified}, "
            f"complaints: {shop['complaints'] or 'none'}."
        )
    else:
        lines.append(f"- Repair shop: '{vendor_name}' is not in the registry.")

    facts = {
        "policy_found": policy is not None,
        "policy_id": policy["policy_id"] if policy else None,
        "within_limit": within_limit,
        "text": "\n".join(lines),
    }
    logger.info(f"📌 Verified facts: policy={facts['policy_id']}, within_limit={within_limit}")
    return facts


def remove_other_customers(policy_text: str, policy_holder: Any) -> str:
    """Drop search results that name a different policyholder."""
    kept = []
    for record in re.split(r"\n\n(?:---\n\n)?", policy_text or ""):
        match = re.search(r"policyholder (\S+?)(?=:|\s)", record)
        if record.strip() and record not in kept and (not match or _same(match.group(1), policy_holder)):
            kept.append(record)
    return "\n\n".join(kept)
