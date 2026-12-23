#!/bin/bash
set -a
source /home/fred9303/.hermes/runtime/config/bots/jiwoo_hermes_bot.env
set +a
cd /home/fred9303/.hermes
/home/fred9303/.hermes/hermes-agent/.venv/bin/python services/runtime/worker.py
