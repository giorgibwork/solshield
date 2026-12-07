"""SolShield — Solana Decentralization & Censorship-Resistant Multi-RPC Toolkit."""
from .decentralization import (
    analyze_vote_accounts,
    compute_gini,
    compute_nakamoto_coefficient,
    fetch_mainnet_snapshot,
    recommend_decentralizing_validators,
)
from .rpc_router import CensorshipResistantRouter, DEFAULT_PUBLIC_RPCS

__all__ = [
    "CensorshipResistantRouter",
    "DEFAULT_PUBLIC_RPCS",
    "analyze_vote_accounts",
    "compute_gini",
    "compute_nakamoto_coefficient",
    "fetch_mainnet_snapshot",
    "recommend_decentralizing_validators",
]
__version__ = "0.2.0"
