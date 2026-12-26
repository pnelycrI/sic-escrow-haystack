"""Build a Haystack MCPToolset that talks to SIC through `npx -y sic-escrow-mcp`.

Safe by default:
- read-only unless allow_writes=True (sic-escrow-mcp still caps each task at SIC_MCP_MAX_TASK_USDC);
- a private key is only read from an environment variable you name. It is handed to the MCP
  subprocess as a Haystack Secret and is never printed, logged or returned;
- Base mainnet (chain id 8453) is refused unless SIC_MAINNET=true is set.
"""
from __future__ import annotations

import json
import os
import shutil
import urllib.request

from haystack.utils import Secret
from haystack_integrations.tools.mcp import MCPToolset, StdioServerInfo

READ_TOOLS = ["sic_config", "sic_quote", "sic_list_tasks", "sic_read_task", "sic_preview_resolve"]
WRITE_TOOLS = [
    "sic_post_task", "sic_assign_worker", "sic_claim", "sic_submit", "sic_accept",
    "sic_finalize", "sic_dispute", "sic_resolve", "sic_refund", "sic_cancel",
]
BASE_MAINNET = 8453


class SicConfigError(RuntimeError):
    """Raised when the toolset would be unsafe or cannot start."""


def chain_id(rpc_url: str) -> int:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []}).encode()
    req = urllib.request.Request(rpc_url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return int(json.load(r)["result"], 16)


def sic_toolset(
    *,
    rpc_url: str | None = None,
    escrow: str | None = None,
    usdc: str | None = None,
    private_key_env: str | None = None,
    allow_writes: bool = False,
    max_task_usdc: str = "5",
    tools: list[str] | None = None,
    package: str = "sic-escrow-mcp",
    invocation_timeout: float = 60.0,
) -> MCPToolset:
    """Return a Haystack MCPToolset exposing SIC tools to a Haystack Agent or ToolInvoker.

    rpc_url / escrow / usdc default to SIC_RPC_URL / SIC_ESCROW_ADDRESS / SIC_USDC_ADDRESS.
    private_key_env names an env var that holds the signer key (for example "POSTER_KEY").
    Without it the toolset is read-only. Write tools are exposed only when allow_writes=True.
    """
    rpc_url = rpc_url or os.environ.get("SIC_RPC_URL")
    escrow = escrow or os.environ.get("SIC_ESCROW_ADDRESS")
    usdc = usdc or os.environ.get("SIC_USDC_ADDRESS")
    if not (rpc_url and escrow and usdc):
        raise SicConfigError("Set rpc_url, escrow and usdc (or SIC_RPC_URL, SIC_ESCROW_ADDRESS, SIC_USDC_ADDRESS).")
    if shutil.which("npx") is None:
        raise SicConfigError("npx not found: install Node.js 20+.")

    mainnet_ok = os.environ.get("SIC_MAINNET", "").lower() == "true"
    if chain_id(rpc_url) == BASE_MAINNET and not mainnet_ok:
        raise SicConfigError("Refusing Base mainnet (chain 8453). Set SIC_MAINNET=true to opt in.")

    env: dict[str, str | Secret] = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", "/tmp"),
        "SIC_RPC_URL": rpc_url,
        "SIC_ESCROW_ADDRESS": escrow,
        "SIC_USDC_ADDRESS": usdc,
        "SIC_MCP_ALLOW_WRITES": "true" if allow_writes else "false",
        "SIC_MCP_MAX_TASK_USDC": max_task_usdc,
    }
    if mainnet_ok:
        env["SIC_MAINNET"] = "true"
    if private_key_env:
        if not os.environ.get(private_key_env):
            raise SicConfigError(f"Environment variable {private_key_env} is empty.")
        env["SIC_PRIVATE_KEY"] = Secret.from_env_var(private_key_env)

    names = tools or (READ_TOOLS + WRITE_TOOLS if allow_writes else READ_TOOLS)
    if not allow_writes and any(n in WRITE_TOOLS for n in names):
        raise SicConfigError("Write tools requested but allow_writes=False.")

    server = StdioServerInfo(command="npx", args=["-y", package], env=env)
    return MCPToolset(
        server_info=server,
        tool_names=names,
        invocation_timeout=invocation_timeout,
        connection_timeout=120.0,
    )
