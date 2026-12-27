#!/bin/zsh
cd "${0:A:h}" || exit 1
exec .venv-v1/bin/python chat.py
