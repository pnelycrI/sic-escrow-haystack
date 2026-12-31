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


def test_default_server_is_pinned(monkeypatch):
    monkeypatch.setattr(ts.shutil, "which", lambda c: "/usr/bin/" + c)
    cmd, args = ts.server_command()
    assert cmd == "npx" and args == ["-y", "sic-escrow-mcp@0.1.2"]


def test_server_dir_uses_local_install(monkeypatch, tmp_path):
    monkeypatch.setattr(ts.shutil, "which", lambda c: "/usr/bin/" + c)
    with pytest.raises(ts.SicConfigError, match="install_audited_server"):
        ts.server_command(server_dir=tmp_path)
    exe = tmp_path / "node_modules" / ".bin" / "sic-escrow-mcp"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/usr/bin/env node\n")
    assert ts.server_command(server_dir=tmp_path) == (str(exe), [])


def test_bundled_manifest_pins_server_and_overrides_zod():
    import json
    m = json.loads(ts.NODE_MANIFEST.read_text())
    assert m["dependencies"]["sic-escrow-mcp"] == "0.1.2"
    assert m["overrides"]["zod"].startswith("^4.6")
