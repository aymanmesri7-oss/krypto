#!/bin/bash
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  echo "Premiere fois : installation, patiente quelques minutes..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
uv run preparer.py
read -p "Appuie sur Entree pour fermer..."
