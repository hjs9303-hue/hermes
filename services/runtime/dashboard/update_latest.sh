#!/usr/bin/env bash
set -euo pipefail
cd /home/fred9303/.hermes
export PYTHONPATH="/home/fred9303/.hermes${PYTHONPATH:+:$PYTHONPATH}"
exec /home/fred9303/.hermes/hermes-agent/.venv/bin/python services/runtime/dashboard/generate_latest.py
