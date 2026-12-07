"""Solana Decentralization, Nakamoto Coefficient & Stake-Rebalancing Telemetry Engine.

Computes verifiable mainnet decentralization metrics directly from Solana JSON-RPC
`getVoteAccounts` + `getEpochInfo` with zero paid API keys:
- Nakamoto Coefficient (33.33% halt superminority + 66.67% liveness threshold)
- Gini Coefficient & Herfindahl-Hirschman Index (HHI)
- Top-10 / Top-20 / Top-33 Stake Concentration & Delinquent Stake Ratio
- Outside-Superminority High-Performance Validator Recommendations (to actively raise Nakamoto!)
"""
from __future__ import annotations

import datetime
import time
from typing import Any

from .rpc_router import CensorshipResistantRouter, DEFAULT_PUBLIC_RPCS

LAMPORTS_PER_SOL = 1_000_000_000


def compute_nakamoto_coefficient(stakes: list[int], threshold_fraction: float = 1.0 / 3.0) -> int:
    """Minimum number of top validators whose cumulative stake strictly exceeds threshold_fraction."""
    clean = sorted((int(s) for s in stakes if int(s) > 0), reverse=True)
    total = sum(clean)
    if total <= 0:
        return 0
    cutoff = total * float(threshold_fraction)
    acc = 0
    for idx, val in enumerate(clean, start=1):
        acc += val
        if acc > cutoff:
            return idx
    return len(clean)


def compute_gini(stakes: list[int]) -> float:
    """Exact Gini inequality index [0.0 = perfectly equal, 1.0 = total concentration]."""
    vals = sorted(int(s) for s in stakes if int(s) > 0)
    n = len(vals)
    if n <= 1:
        return 0.0
    total = sum(vals)
    if total <= 0:
        return 0.0
    weighted = sum((2 * i - n - 1) * v for i, v in enumerate(vals, start=1))
    return round(weighted / (n * total), 4)


def _recent_epoch_credits(validator: dict[str, Any]) -> int:
    ec = validator.get("epochCredits") or []
    if not ec or not isinstance(ec, list):
        return 0
    last = ec[-1]
    if isinstance(last, list) and len(last) >= 3:
        return max(0, int(last[1]) - int(last[2]))
    return 0


def recommend_decentralizing_validators(
    current_validators: list[dict[str, Any]],
    *,
    nakamoto: int,
    max_commission: int = 5,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Select high-performance validators strictly OUTSIDE the Superminority to raise Nakamoto."""
    ordered = sorted(current_validators, key=lambda v: int(v.get("activatedStake") or 0), reverse=True)
    total_active = sum(int(v.get("activatedStake") or 0) for v in ordered) or 1
    # Exclude the top `nakamoto` superminority + buffer of next 5 largest validators
    exclude_top = max(nakamoto + 5, 20)
    outside = ordered[exclude_top:]

    credits_list = sorted(_recent_epoch_credits(v) for v in outside if _recent_epoch_credits(v) > 0)
    median_credits = credits_list[len(credits_list) // 2] if credits_list else 0
    min_credits = int(median_credits * 0.90)

    picks: list[dict[str, Any]] = []
    for idx, v in enumerate(outside, start=exclude_top + 1):
        comm = int(v.get("commission") if v.get("commission") is not None else 100)
        stake_lamports = int(v.get("activatedStake") or 0)
        stake_sol = stake_lamports / LAMPORTS_PER_SOL
        ec = _recent_epoch_credits(v)
        if comm > max_commission:
            continue
        if stake_sol < 10_000 or stake_sol > 1_500_000:
            continue
        if min_credits > 0 and ec < min_credits:
            continue
        score = round(
            (100.0 - comm * 8.0)
            + (20.0 * min(1.2, ec / max(median_credits, 1)))
            - (stake_sol / 250_000.0),
            2,
        )
        vote_pk = str(v.get("votePubkey") or "")
        picks.append({
            "rank_by_stake": idx,
            "vote_pubkey": vote_pk,
            "node_pubkey": str(v.get("nodePubkey") or ""),
            "commission_pct": comm,
            "active_stake_sol": round(stake_sol, 1),
            "stake_share_pct": round((stake_lamports / total_active) * 100.0, 4),
            "recent_epoch_credits": ec,
            "decentralization_score": score,
            "delegate_cmd": f"solana delegate-stake <STAKE_ACCOUNT> {vote_pk}",
        })

    picks.sort(key=lambda x: x["decentralization_score"], reverse=True)
    return picks[: max(1, int(limit))]


def analyze_vote_accounts(
    vote_accounts: dict[str, Any],
    epoch_info: dict[str, Any] | None = None,
    *,
    top_n: int = 25,
) -> dict[str, Any]:
    """Compute complete verifiable decentralization & censorship-resistance metrics."""
    cur = vote_accounts.get("current") or []
    delinq = vote_accounts.get("delinquent") or []

    cur_sorted = sorted(cur, key=lambda v: int(v.get("activatedStake") or 0), reverse=True)
    stakes = [int(v.get("activatedStake") or 0) for v in cur_sorted]
    total_active = sum(stakes)
    total_delinq = sum(int(v.get("activatedStake") or 0) for v in delinq)
    total_all = total_active + total_delinq

    nakamoto_33 = compute_nakamoto_coefficient(stakes, 1.0 / 3.0)
    supermajority_66 = compute_nakamoto_coefficient(stakes, 2.0 / 3.0)
    gini = compute_gini(stakes)
    hhi = round(sum((s / max(total_active, 1)) ** 2 for s in stakes) * 10_000.0, 1)

    top10_pct = round(sum(stakes[:10]) / max(total_active, 1) * 100.0, 2)
    top20_pct = round(sum(stakes[:20]) / max(total_active, 1) * 100.0, 2)
    top33_pct = round(sum(stakes[:33]) / max(total_active, 1) * 100.0, 2)
    delinq_pct = round(total_delinq / max(total_all, 1) * 100.0, 3)

    # Composite decentralization score (0-100): rewards higher Nakamoto, lower HHI & delinquency
    health_score = round(
        max(0.0, min(100.0, (nakamoto_33 * 2.2) + (1.0 - gini) * 35.0 + max(0.0, 25.0 - delinq_pct * 4.0) - (hhi / 80.0))),
        1,
    )

    superminority: list[dict[str, Any]] = []
    cum_pct = 0.0
    for idx, v in enumerate(cur_sorted[: max(nakamoto_33, top_n)], start=1):
        s = int(v.get("activatedStake") or 0)
        pct = (s / max(total_active, 1)) * 100.0
        cum_pct += pct
        superminority.append({
            "rank": idx,
            "in_superminority": idx <= nakamoto_33,
            "vote_pubkey": str(v.get("votePubkey") or ""),
            "node_pubkey": str(v.get("nodePubkey") or ""),
            "commission_pct": int(v.get("commission") if v.get("commission") is not None else 0),
            "active_stake_sol": round(s / LAMPORTS_PER_SOL, 1),
            "stake_share_pct": round(pct, 3),
            "cumulative_pct": round(cum_pct, 2),
        })

    recs = recommend_decentralizing_validators(cur_sorted, nakamoto=nakamoto_33, limit=20)
    ep = epoch_info or {}
    return {
        "ok": True,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "network": "mainnet-beta",
        "epoch": int(ep.get("epoch") or 0),
        "absolute_slot": int(ep.get("absoluteSlot") or 0),
        "transaction_count": int(ep.get("transactionCount") or 0),
        "metrics": {
            "nakamoto_coefficient": nakamoto_33,
            "liveness_supermajority_count": supermajority_66,
            "decentralization_health_score": health_score,
            "gini_coefficient": gini,
            "hhi_index": hhi,
            "active_validators": len(cur),
            "delinquent_validators": len(delinq),
            "total_active_stake_sol": round(total_active / LAMPORTS_PER_SOL, 1),
            "delinquent_stake_sol": round(total_delinq / LAMPORTS_PER_SOL, 1),
            "delinquent_stake_pct": delinq_pct,
            "top10_stake_pct": top10_pct,
            "top20_stake_pct": top20_pct,
            "top33_stake_pct": top33_pct,
        },
        "superminority_validators": superminority,
        "recommended_rebalance_validators": recs,
    }


def fetch_mainnet_snapshot(
    *,
    router: CensorshipResistantRouter | None = None,
) -> dict[str, Any]:
    """Fetch live Solana Mainnet-Beta telemetry + multi-RPC censorship health snapshot."""
    t0 = time.perf_counter()
    rt = router or CensorshipResistantRouter(DEFAULT_PUBLIC_RPCS)
    rpc_probe = rt.probe_endpoints(commitment="confirmed")
    ep_res = rt.call_with_failover("getEpochInfo")
    va_res = rt.call_with_failover("getVoteAccounts")
    if not va_res["ok"] or not isinstance(va_res["result"], dict):
        return {
            "ok": False,
            "error": "vote_accounts_rpc_failed",
            "rpc_probe": rpc_probe,
            "failover_errors": va_res.get("failover_errors", []),
        }
    analysis = analyze_vote_accounts(va_res["result"], ep_res["result"] if ep_res["ok"] else {})
    analysis["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    analysis["rpc_provider_used"] = va_res["provider"]
    analysis["rpc_probe"] = rpc_probe
    return analysis
