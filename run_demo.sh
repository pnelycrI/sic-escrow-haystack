#!/usr/bin/env bash
# One command: local Anvil + SIC contracts + two Haystack agents settling one task.
# Keys below are the PUBLIC Anvil development accounts #3 and #4 from the Foundry book.
# They hold no value and are refused by demo.py on any chain other than 31337/1337.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
[[ -d "${HOME}/.foundry/bin" ]] && export PATH="${HOME}/.foundry/bin:${PATH}"

SIC_REF="${SIC_REF:-main}"
PORT="${PORT:-18545}"
RPC="http://127.0.0.1:${PORT}"
PY="${PYTHON:-python3}"

for cmd in git forge anvil cast node npx "$PY"; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "Missing $cmd (need Foundry, Node 20+, Python 3.10+)." >&2; exit 1; }
done

if [[ ! -d .sic ]]; then
  echo "Cloning siccfo/sic-escrow (${SIC_REF}) into .sic/"
  git clone -q --depth 1 --branch "$SIC_REF" https://github.com/siccfo/sic-escrow .sic
  (cd .sic && forge install -q foundry-rs/forge-std@v1.11.0 OpenZeppelin/openzeppelin-contracts@v5.3.0 >/dev/null)
fi

"$PY" -c "import haystack, haystack_integrations.tools.mcp" 2>/dev/null || {
  echo "Installing Python deps (requirements.txt)"; "$PY" -m pip install -q -r requirements.txt; }

ANVIL_LOG="$(mktemp)"
anvil --host 127.0.0.1 --port "$PORT" --chain-id 31337 --silent >"$ANVIL_LOG" 2>&1 &
ANVIL_PID=$!
trap 'kill $ANVIL_PID 2>/dev/null || true; rm -f "$ANVIL_LOG"' EXIT
for _ in $(seq 1 50); do cast chain-id --rpc-url "$RPC" >/dev/null 2>&1 && break; sleep 0.1; done

echo "Deploying MockUSDC + SICEscrow on Anvil (${RPC})"
OUT="$(cd .sic && PRIVATE_KEY=0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80 \
  forge script script/DeployLocal.s.sol:DeployLocal --rpc-url "$RPC" --broadcast --non-interactive 2>&1)"
export SIC_RPC_URL="$RPC"
export SIC_USDC_ADDRESS="$(grep -Eo 'USDC 0x[0-9a-fA-F]{40}' <<<"$OUT" | head -1 | cut -d' ' -f2)"
export SIC_ESCROW_ADDRESS="$(grep -Eo 'ESCROW 0x[0-9a-fA-F]{40}' <<<"$OUT" | head -1 | cut -d' ' -f2)"
echo "   USDC   ${SIC_USDC_ADDRESS}"
echo "   ESCROW ${SIC_ESCROW_ADDRESS}"

export POSTER_KEY=0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6   # Anvil #3 (public)
export WORKER_KEY=0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a   # Anvil #4 (public)
export WORKER_ADDRESS=0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65

bal() { cast call "$SIC_USDC_ADDRESS" "balanceOf(address)(uint256)" "$1" --rpc-url "$RPC" | awk '{print $1/1e6" USDC"}'; }
echo "Worker balance before: $(bal $WORKER_ADDRESS)"
echo
"$PY" demo.py "$@"
echo
echo "Worker balance after:  $(bal $WORKER_ADDRESS)"
