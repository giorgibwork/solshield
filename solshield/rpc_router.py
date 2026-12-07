"""Censorship-Resistant Multi-RPC Failover Router & Slot-Divergence Detector for Solana.

Zero external dependencies (pure Python stdlib). Protects Solana dApps, wallets, and bots from
single-RPC censorship, stale forks, silent rate-limits, and regional outages by probing
independent RPC providers in parallel, verifying quorum agreement, and failing over cleanly.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import statistics
import time
from typing import Any, Callable
import urllib.request

DEFAULT_PUBLIC_RPCS: tuple[dict[str, str], ...] = (
    {"name": "publicnode", "url": "https://solana-rpc.publicnode.com"},
    {"name": "solana_official", "url": "https://api.mainnet-beta.solana.com"},
    {"name": "leorpc_free", "url": "https://solana.leorpc.com/?api_key=FREE"},
)


def default_json_rpc_transport(url: str, payload: dict[str, Any], timeout_s: float = 8.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "SolShield-Router/0.2 (+https://github.com/giorgibwork/solshield)",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


class CensorshipResistantRouter:
    """Parallel multi-RPC failover router with slot-skew & censorship-divergence detection."""

    def __init__(
        self,
        endpoints: list[dict[str, str]] | tuple[dict[str, str], ...] = DEFAULT_PUBLIC_RPCS,
        *,
        timeout_s: float = 8.0,
        max_slot_skew: int = 18,
        transport: Callable[[str, dict[str, Any], float], dict[str, Any]] | None = None,
    ) -> None:
        self.endpoints = [dict(ep) for ep in endpoints]
        self.timeout_s = float(timeout_s)
        self.max_slot_skew = int(max_slot_skew)
        self._transport = transport or default_json_rpc_transport

    def _call_one(self, ep: dict[str, str], method: str, params: list[Any] | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}
        try:
            raw = self._transport(ep["url"], payload, self.timeout_s)
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if isinstance(raw, dict) and "error" in raw and raw["error"] is not None:
                return {"name": ep["name"], "url": ep["url"], "ok": False, "ms": ms, "error": str(raw["error"])[:180], "result": None}
            return {"name": ep["name"], "url": ep["url"], "ok": True, "ms": ms, "error": "", "result": raw.get("result") if isinstance(raw, dict) else raw}
        except Exception as exc:
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return {"name": ep["name"], "url": ep["url"], "ok": False, "ms": ms, "error": f"{type(exc).__name__}: {str(exc)[:140]}", "result": None}

    def probe_endpoints(self, *, commitment: str = "confirmed") -> dict[str, Any]:
        """Probe all RPC endpoints in parallel and detect lag, outage, or censorship divergence."""
        t0 = time.perf_counter()
        results: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=max(1, len(self.endpoints))) as ex:
            futs = [ex.submit(self._call_one, ep, "getSlot", [{"commitment": commitment}]) for ep in self.endpoints]
            for fut in as_completed(futs):
                results.append(fut.result())

        results.sort(key=lambda r: (not r["ok"], r["ms"]))
        ok_slots = [int(r["result"]) for r in results if r["ok"] and isinstance(r["result"], int)]
        median_slot = int(statistics.median(ok_slots)) if ok_slots else 0
        max_slot = max(ok_slots) if ok_slots else 0
        alerts: list[str] = []

        for r in results:
            if r["ok"] and isinstance(r["result"], int):
                skew = max_slot - int(r["result"])
                r["slot"] = int(r["result"])
                r["slot_skew"] = skew
                if skew > self.max_slot_skew:
                    r["status"] = "LAGGING_OR_FORKED"
                    alerts.append(f"{r['name']} lagging by {skew} slots behind tip ({max_slot})")
                else:
                    r["status"] = "HEALTHY"
            else:
                r["slot"] = None
                r["slot_skew"] = None
                r["status"] = "UNREACHABLE_OR_BLOCKED"
                alerts.append(f"{r['name']} failed ({r['error'][:80]})")

        healthy_count = sum(1 for r in results if r["status"] == "HEALTHY")
        return {
            "ok": healthy_count >= 1,
            "ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "commitment": commitment,
            "healthy_count": healthy_count,
            "total_endpoints": len(results),
            "tip_slot": max_slot,
            "median_slot": median_slot,
            "censorship_or_divergence_alerts": alerts,
            "endpoints": results,
        }

    def call_with_failover(self, method: str, params: list[Any] | None = None) -> dict[str, Any]:
        """Execute a Solana JSON-RPC call with deterministic multi-endpoint failover."""
        errors: list[dict[str, Any]] = []
        for ep in self.endpoints:
            res = self._call_one(ep, method, params)
            if res["ok"]:
                return {
                    "ok": True,
                    "provider": res["name"],
                    "ms": res["ms"],
                    "result": res["result"],
                    "failover_errors": errors,
                }
            errors.append({"provider": res["name"], "error": res["error"], "ms": res["ms"]})
        return {"ok": False, "provider": "", "ms": 0.0, "result": None, "failover_errors": errors}

    def quorum_verify(
        self,
        method: str,
        params: list[Any] | None = None,
        *,
        min_agree: int = 2,
    ) -> dict[str, Any]:
        """Query all endpoints in parallel and verify whether >= min_agree independent nodes concur."""
        with ThreadPoolExecutor(max_workers=max(1, len(self.endpoints))) as ex:
            futs = [ex.submit(self._call_one, ep, method, params) for ep in self.endpoints]
            responses = [f.result() for f in as_completed(futs)]

        buckets: dict[str, list[dict[str, Any]]] = {}
        for r in responses:
            if not r["ok"]:
                continue
            key = json.dumps(r["result"], sort_keys=True, default=str)
            buckets.setdefault(key, []).append(r)

        best_group = max(buckets.values(), key=len) if buckets else []
        divergent = len(buckets) > 1
        return {
            "ok": len(best_group) >= min_agree,
            "quorum_achieved": len(best_group) >= min_agree,
            "agreeing_providers": [r["name"] for r in best_group],
            "total_ok": sum(1 for r in responses if r["ok"]),
            "divergent_responses": divergent,
            "result": best_group[0]["result"] if best_group else None,
            "responses": [{"name": r["name"], "ok": r["ok"], "ms": r["ms"], "error": r["error"]} for r in responses],
        }
