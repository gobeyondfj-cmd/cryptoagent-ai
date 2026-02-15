"""Well-known contract addresses per chain."""

from __future__ import annotations

from core.types import ChainId

# Native ETH sentinel address (used by protocols to represent native gas token)
NATIVE_TOKEN = "0xEeeeeEeeeEeEeeEeEeEeeEEEeeeeEeeeeeeeEEeE"

# WETH addresses per chain
WETH: dict[int, str] = {
    ChainId.ETHEREUM: "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
    ChainId.BASE: "0x4200000000000000000000000000000000000006",
    ChainId.ARBITRUM: "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
    ChainId.POLYGON: "0x0d500B1d8E8eF31E21C99d1Db9A6444d3ADf1270",  # WMATIC
}

# USDC addresses per chain
USDC: dict[int, str] = {
    ChainId.ETHEREUM: "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
    ChainId.BASE: "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
    ChainId.ARBITRUM: "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
    ChainId.POLYGON: "0x3c499c542cEF5E3811e1192ce70d8cC03d5c3359",
}

# USDT addresses per chain
USDT: dict[int, str] = {
    ChainId.ETHEREUM: "0xdAC17F958D2ee523a2206206994597C13D831ec7",
    ChainId.ARBITRUM: "0xFd086bC7CD5C481DCC9C85ebE478A1C0b69FCbb9",
    ChainId.POLYGON: "0xc2132D05D31c914a87C6611C10748AEb04B58e8F",
}

# DAI addresses per chain
DAI: dict[int, str] = {
    ChainId.ETHEREUM: "0x6B175474E89094C44Da98b954EedeAC495271d0F",
    ChainId.BASE: "0x50c5725949A6F0c72E6C4a641F24049A917DB0Cb",
    ChainId.ARBITRUM: "0xDA10009cBd5D07dd0CeCc66161FC93D7c9000da1",
    ChainId.POLYGON: "0x8f3Cf7ad23Cd3CaDbD9735AFf958023239c6A063",
}

# Multicall3 — same address on all supported chains
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"

# ERC-20 minimal ABI for balance/approve/transfer
ERC20_ABI = [
    {
        "constant": True,
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "decimals",
        "outputs": [{"name": "", "type": "uint8"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "symbol",
        "outputs": [{"name": "", "type": "string"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "name",
        "outputs": [{"name": "", "type": "string"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [
            {"name": "owner", "type": "address"},
            {"name": "spender", "type": "address"},
        ],
        "name": "allowance",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "spender", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "to", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "transfer",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
    {
        "constant": False,
        "inputs": [
            {"name": "from", "type": "address"},
            {"name": "to", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "name": "transferFrom",
        "outputs": [{"name": "", "type": "bool"}],
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [],
        "name": "totalSupply",
        "outputs": [{"name": "", "type": "uint256"}],
        "type": "function",
    },
]
