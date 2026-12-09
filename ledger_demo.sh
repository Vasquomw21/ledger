#!/bin/bash
# ledger_demo.sh — one-command, read-only walkthrough of a Ledger project.
#
# To audit a project: clone, then (no install needed — pure stdlib):
#   ./ledger_demo.sh                       # tour THIS project
#   ./ledger_demo.sh /path/to/project            # tour another Ledger project
#
# It runs the full commit-time gate set read-only — project health, the dashboard, the
# quote check (corpus-gated), the provenance / citation / structure / assessment
# gates, the opt-in coverage / attestation / selection / source-flow / unit / synthesis
# gates, and wiki health — then the Mermaid graph, validity analysis, and faithfulness
# worklist. It changes nothing and is safe to run anywhere.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/ledger_cli.py" demo "$@"
