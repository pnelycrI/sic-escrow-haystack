"""Offline safety tests: no network, no keys."""
import pytest

import sic_haystack.toolset as ts


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("SIC_RPC_URL", "http://rpc.invalid")
    monkeypatch.setenv("SIC_ESCROW_ADDRESS", "0x" + "11" * 20)
    monkeypatch.setenv("SIC_USDC_ADDRESS", "0x" + "22" * 20)
    monkeypatch.delenv("SIC_MAINNET", raising=False)


def test_refuses_base_mainnet(monkeypatch):
    monkeypatch.setattr(ts, "chain_id", lambda url: 8453)
    with pytest.raises(ts.SicConfigError, match="mainnet"):
        ts.sic_toolset()


def test_mainnet_opt_in(monkeypatch):
    monkeypatch.setattr(ts, "chain_id", lambda url: 8453)
    monkeypatch.setenv("SIC_MAINNET", "true")
    t = ts.sic_toolset()
    assert t is not None


def test_read_only_by_default(monkeypatch):
    monkeypatch.setattr(ts, "chain_id", lambda url: 31337)
    with pytest.raises(ts.SicConfigError, match="allow_writes"):
        ts.sic_toolset(tools=["sic_post_task"])


def test_key_must_exist_and_is_not_inlined(monkeypatch):
    monkeypatch.setattr(ts, "chain_id", lambda url: 31337)
    with pytest.raises(ts.SicConfigError, match="empty"):
        ts.sic_toolset(private_key_env="NOPE_KEY")
    monkeypatch.setenv("MY_KEY", "0x" + "ab" * 32)
    t = ts.sic_toolset(private_key_env="MY_KEY", allow_writes=True)
    assert ("ab" * 32) not in repr(t.to_dict() if hasattr(t, "to_dict") else t)
