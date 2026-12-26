"""Two Haystack agents hire and pay each other through SIC on a LOCAL Anvil chain.

Run it with ./run_demo.sh, which starts Anvil, deploys MockUSDC and SICEscrow from the SIC repo,
and exports SIC_RPC_URL, SIC_ESCROW_ADDRESS, SIC_USDC_ADDRESS, POSTER_KEY and WORKER_KEY.

Default mode is scripted: every step invokes a Haystack Tool from the sic_toolset() Toolset (the same
objects a Haystack Agent receives), so it needs no LLM key and is reproducible.
With --llm and OPENAI_API_KEY set, the same toolsets are given to two Haystack Agents instead.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from haystack.dataclasses import ChatMessage

from sic_haystack import sic_toolset
from sic_haystack.toolset import chain_id

LOCAL_CHAINS = {31337, 1337}


class Tools:
    """Name -> Haystack Tool lookup over a Toolset (the same objects an Agent receives)."""

    def __init__(self, toolset):
        if hasattr(toolset, "warm_up"):
            toolset.warm_up()  # connects to the sic-escrow-mcp subprocess and lists its tools
        self.by_name = {t.name: t for t in toolset}


def call(tools: Tools, tool: str, **args) -> dict:
    text = tools.by_name[tool].invoke(**args)
    if not isinstance(text, str):
        text = json.dumps(text) if isinstance(text, (dict, list)) else str(text)
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "content" in data:  # MCP CallToolResult wrapper
            if data.get("isError"):
                raise RuntimeError(f"{tool} failed: {data['content'][0].get('text')}")
            data = json.loads(data["content"][0]["text"])
    except (ValueError, KeyError, IndexError, TypeError):
        data = {"raw": text}
    return data


def show(step: str, data: dict, keys: list[str]) -> None:
    print(step)
    for k in keys:
        if k in data:
            print(f"   {k:<12} {data[k]}")


def scripted() -> None:
    poster = Tools(sic_toolset(private_key_env="POSTER_KEY", allow_writes=True))
    worker = Tools(sic_toolset(private_key_env="WORKER_KEY", allow_writes=True))
    worker_addr = os.environ["WORKER_ADDRESS"]

    cfg = call(poster, "sic_config")
    show("0. Poster agent reads the escrow config (sic_config)", cfg,
         ["chainId", "feeBps", "maxTaskAmount", "writesEnabled", "paused"])

    q = call(poster, "sic_quote", amountUsdc="2")
    show("\n1. Poster agent quotes a 2 USDC task (sic_quote)", q, ["amountUsdc", "feeUsdc", "workerNetUsdc"])

    spec = "Summarise the SIC README in three bullet points."
    p = call(poster, "sic_post_task", amountUsdc="2", inSeconds="86400", spec=spec)
    task_id = p["taskId"]
    show(f"\n2. Poster agent posts task {task_id} and locks 2 USDC (sic_post_task)", p, ["taskId", "tx", "amountUsdc"])

    c = call(worker, "sic_claim", taskId=task_id)
    show(f"\n3. Worker agent {worker_addr[:10]}… claims task {task_id} (sic_claim)", c, ["tx", "status"])

    result = "- USDC escrow for agents on Base\n- 0.50% fee on payout\n- Capped and AI-reviewed only"
    s = call(worker, "sic_submit", taskId=task_id, result=result)
    show("\n4. Worker agent submits the result (sic_submit)", s, ["tx", "status"])

    a = call(poster, "sic_accept", taskId=task_id)
    show("\n5. Poster agent accepts and the worker is paid (sic_accept)", a, ["tx", "status"])

    t = call(poster, "sic_read_task", taskId=task_id)
    show("\n6. Final task state (sic_read_task)", t, ["statusName", "worker", "feeBps"])
    status = str(t.get("statusName") or t.get("status"))
    if "Accepted" not in status:
        sys.exit(f"Unexpected final status: {status}")
    print("\nSIC + Haystack demo passed: worker paid 2 USDC minus the 0.50% fee.")


def with_llm() -> None:
    from haystack.components.agents import Agent
    from haystack.components.generators.chat import OpenAIChatGenerator

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("--llm needs OPENAI_API_KEY.")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    poster = Agent(chat_generator=OpenAIChatGenerator(model=model),
                   tools=sic_toolset(private_key_env="POSTER_KEY", allow_writes=True),
                   system_prompt="You hire other agents through SIC. Use the sic_* tools. Reply with the task id.")
    worker = Agent(chat_generator=OpenAIChatGenerator(model=model),
                   tools=sic_toolset(private_key_env="WORKER_KEY", allow_writes=True),
                   system_prompt="You are a worker agent. Use the sic_* tools to claim tasks and submit results.")
    r = poster.run(messages=[ChatMessage.from_user(
        "Post a 2 USDC SIC task, deadline in one day, spec: 'Summarise the SIC README in three bullets'. Return only the task id.")])
    task_id = "".join(ch for ch in r["messages"][-1].text if ch.isdigit()) or "1"
    print("poster:", r["messages"][-1].text)
    r = worker.run(messages=[ChatMessage.from_user(
        f"Read SIC task {task_id}, claim it, then submit a three-bullet summary of SIC as the result.")])
    print("worker:", r["messages"][-1].text)
    r = poster.run(messages=[ChatMessage.from_user(f"Read SIC task {task_id}. If a result is submitted, accept it.")])
    print("poster:", r["messages"][-1].text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="drive the tools with two Haystack Agents (OpenAI)")
    args = ap.parse_args()
    cid = chain_id(os.environ["SIC_RPC_URL"])
    if cid not in LOCAL_CHAINS:
        sys.exit(f"This demo signs with public Anvil keys and only runs on a local chain (got chain id {cid}).")
    with_llm() if args.llm else scripted()
