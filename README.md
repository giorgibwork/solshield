# SolShield — Solana Decentralization & Censorship-Resistance Toolkit

[![CI & Live Telemetry](https://github.com/giorgibwork/solshield/actions/workflows/ci_and_telemetry.yml/badge.svg)](https://github.com/giorgibwork/solshield/actions/workflows/ci_and_telemetry.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-14f195.svg)](LICENSE)
[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-GitHub%20Pages-00d4ff)](https://giorgibwork.github.io/solshield/)

**Zero-dependency, open-source infrastructure for measuring Solana's real-time Nakamoto Coefficient, detecting RPC censorship/slot divergence across independent providers, and guiding stake rebalancing outside the Superminority.**

Built in Georgia for the global Solana & Superteam Georgia developer ecosystem (with full English + ქართული dashboard localization).

## Why SolShield Exists
1. **Single-RPC Censorship & Outage Risk:** Most Solana dApps and trading/payment bots rely on one RPC provider. If that provider silently drops transactions, lags behind tip, or geo-blocks users, the dApp fails. `CensorshipResistantRouter` probes independent RPC nodes in parallel, verifies multi-node quorum agreement, and fails over automatically.
2. **Superminority Concentration:** Solana's halt threshold (`>33.33%` active stake) is controlled by a small superminority of top validators. SolShield computes live Nakamoto Coefficient, Gini, HHI, and filters for high-credit, low-commission validators **strictly outside the superminority** so stakers actively decentralize the network.

## Quickstart (Zero Paid API Keys)
```bash
git clone https://github.com/giorgibwork/solshield.git
cd solshield
python3 -m unittest discover -s tests -v

# 1. Capture live Solana Mainnet-Beta Nakamoto + Multi-RPC telemetry
python3 -m solshield snapshot --out docs/data/mainnet_snapshot.json

# 2. Probe independent RPC endpoints for slot-skew & censorship divergence
python3 -m solshield route --commitment confirmed

# 3. Get top outside-superminority validators to raise Solana's Nakamoto Coefficient
python3 -m solshield rebalance --limit 10
```

## Python SDK Usage
```python
from solshield import CensorshipResistantRouter, fetch_mainnet_snapshot

router = CensorshipResistantRouter()
probe = router.probe_endpoints()          # Detect lagging / blocked RPCs
slot = router.quorum_verify("getSlot")    # Require >=2 independent RPCs to agree
snap = fetch_mainnet_snapshot()           # Live Nakamoto, Gini, HHI & rebalance list
print("Live Nakamoto Coefficient:", snap["metrics"]["nakamoto_coefficient"])
```

## Live Dashboard
Open **`https://giorgibwork.github.io/solshield/`** — auto-updated every 6 hours from Solana Mainnet-Beta via GitHub Actions with an instant browser-side live RPC refresh button and EN / ქართული toggle.
