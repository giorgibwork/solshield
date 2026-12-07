"""Unit tests for SolShield decentralization math & censorship-resistant multi-RPC failover."""
from __future__ import annotations

import unittest

from solshield.decentralization import (
    analyze_vote_accounts,
    compute_gini,
    compute_nakamoto_coefficient,
    recommend_decentralizing_validators,
)
from solshield.rpc_router import CensorshipResistantRouter


def _fake_vote_accounts() -> dict:
    # 30 validators with skewed stakes: top 3 hold 40% (>33.33%) -> Nakamoto = 3
    cur = []
    stakes_sol = [180_000, 120_000, 110_000] + [22_000] * 27
    for i, sol in enumerate(stakes_sol, start=1):
        cur.append({
            "votePubkey": f"VotePubkey{i:03d}SolShieldDemo11111111111111111",
            "nodePubkey": f"NodePubkey{i:03d}SolShieldDemo11111111111111111",
            "activatedStake": sol * 1_000_000_000,
            "commission": 0 if i % 2 == 0 else 5,
            "epochCredits": [[1107, 410000, 10000]],
        })
    return {
        "current": cur,
        "delinquent": [{"votePubkey": "Delinq1", "activatedStake": 10_000 * 1_000_000_000}],
    }


class TestSolShield(unittest.TestCase):
    def test_nakamoto_and_gini_math(self) -> None:
        self.assertEqual(compute_nakamoto_coefficient([50, 30, 20]), 1)
        self.assertEqual(compute_nakamoto_coefficient([25, 25, 25, 25]), 2)
        self.assertEqual(compute_gini([100, 100, 100, 100]), 0.0)
        self.assertGreater(compute_gini([1000, 10, 10, 10]), 0.6)

    def test_analyze_and_superminority_exclusion(self) -> None:
        va = _fake_vote_accounts()
        res = analyze_vote_accounts(va, {"epoch": 1107, "absoluteSlot": 478570000, "transactionCount": 570000000000})
        self.assertTrue(res["ok"])
        m = res["metrics"]
        self.assertEqual(m["nakamoto_coefficient"], 3)
        self.assertEqual(m["active_validators"], 30)
        self.assertEqual(m["delinquent_validators"], 1)
        recs = recommend_decentralizing_validators(va["current"], nakamoto=3, max_commission=5, limit=10)
        self.assertTrue(len(recs) >= 5)
        # Strictly excludes top superminority validators (ranks 1..20)
        for r in recs:
            self.assertGreater(r["rank_by_stake"], 20)
            self.assertLessEqual(r["commission_pct"], 5)

    def test_censorship_resistant_failover_and_divergence_detection(self) -> None:
        def mock_transport(url: str, payload: dict, timeout_s: float) -> dict:
            if "censored" in url:
                raise ConnectionError("403 blocked by RPC provider")
            if "lagging" in url:
                return {"jsonrpc": "2.0", "id": 1, "result": 478570000}
            return {"jsonrpc": "2.0", "id": 1, "result": 478570100}

        eps = [
            {"name": "censored_rpc", "url": "https://censored.example"},
            {"name": "lagging_rpc", "url": "https://lagging.example"},
            {"name": "healthy_a", "url": "https://healthy-a.example"},
            {"name": "healthy_b", "url": "https://healthy-b.example"},
        ]
        rt = CensorshipResistantRouter(eps, max_slot_skew=15, transport=mock_transport)
        probe = rt.probe_endpoints()
        self.assertTrue(probe["ok"])
        self.assertEqual(probe["healthy_count"], 2)
        self.assertEqual(probe["tip_slot"], 478570100)
        self.assertGreaterEqual(len(probe["censorship_or_divergence_alerts"]), 2)

        # Failover bypasses censored RPC #1 automatically
        fo = rt.call_with_failover("getSlot")
        self.assertTrue(fo["ok"])
        self.assertEqual(len(fo["failover_errors"]), 1)

        # Quorum confirms 2 independent healthy providers agree despite divergent lagging node
        q = rt.quorum_verify("getSlot", min_agree=2)
        self.assertTrue(q["quorum_achieved"])
        self.assertTrue(q["divergent_responses"])
        self.assertEqual(q["result"], 478570100)


if __name__ == "__main__":
    unittest.main()
