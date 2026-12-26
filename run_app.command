#!/bin/zsh
cd "${0:A:h}" || exit 1
if [[ $# -eq 0 && -f models/mac-8bit-pilot/run.json ]]; then
    exec ./run_mac.command
fi
exec .venv/bin/python -m text2sql.cli ui "$@"
