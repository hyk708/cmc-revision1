import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/sanitize_repro.py"


def screen(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args, str(directory)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://eth-sepolia.g.alchemy.com/v2/example-key",
        "wss://sepolia.infura.io/v3/example-key",
        "wss://sepolia.infura.io/ws/v3/example-key",
        "https://demo.quiknode.pro/example-key/",
        "https://rpc.ankr.com/eth_sepolia/example-key",
        "https://sepolia.gateway.tenderly.co/example-key",
        "https://rpc.example.org/path?network=test&token=example-key",
        "https://rpc.example.org/?apikey=abc",
    ],
)
def test_sanitize_rejects_rpc_key_url(tmp_path: Path, url: str) -> None:
    _ = (tmp_path / "summary.json").write_text(json.dumps({"rpc_url": url}))
    result = screen(tmp_path)
    assert result.returncode != 0
    assert "contains RPC" in result.stderr
    assert url not in result.stderr
    assert not (tmp_path / "manifest.json").exists()


@pytest.mark.parametrize("key", ["mnemonic", "seed_phrase", "seedPhrase"])
def test_sanitize_rejects_recovery_phrase(tmp_path: Path, key: str) -> None:
    _ = (tmp_path / "summary.json").write_text(json.dumps({key: "example words"}))
    result = screen(tmp_path)
    assert result.returncode != 0
    assert "wallet recovery phrase" in result.stderr
    assert "example words" not in result.stderr


def test_sanitize_passes_clean_sepolia_summary(tmp_path: Path) -> None:
    summary = {
        "chain_id": 11155111,
        "contract_address": "0x" + "ab" * 20,
        "tx_hashes": ["0x" + "cd" * 32, "0x" + "ef" * 32],
        "block_numbers": [123, 124],
        "gas_used": [159001, 141010],
        "latencies_ms": [101.4, 199.5],
        "rpc_url": "https://rpc.ankr.com/eth_sepolia",
    }
    _ = (tmp_path / "summary.json").write_text(json.dumps(summary))
    assert screen(tmp_path).returncode == 0
    check = screen(tmp_path, "--check")
    assert check.returncode == 0
    assert "SHA-256 verified for 1 files" in check.stdout
