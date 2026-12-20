#!/bin/bash
S=/home/fred9303/.hermes/scripts
python3 "$S/wire_check.py" --new-only 2>&1 | head -6
