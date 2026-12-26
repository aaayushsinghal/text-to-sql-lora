#!/bin/zsh
cd "${0:A:h}" || exit 1
export GRADIO_ANALYTICS_ENABLED=False
export HF_HUB_OFFLINE=1
export TEXT2SQL_OPEN_BROWSER="${TEXT2SQL_OPEN_BROWSER:-1}"
exec .venv/bin/python -m text2sql.cli ui --mac --adapter models/mac-8bit-full --port 7861 "$@"
