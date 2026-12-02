#!/usr/bin/env bash
# Installs claudepool into ~/.local/bin.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/bin/claudepool"
DEST_DIR="$HOME/.local/bin"
DEST="$DEST_DIR/claudepool"

mkdir -p "$DEST_DIR"
cp "$SRC" "$DEST"
chmod +x "$DEST"

echo "Installed: $DEST"

case ":$PATH:" in
  *":$DEST_DIR:"*) ;;
  *) echo "Note: $DEST_DIR is not on your PATH. Add it in your shell rc, e.g.:"
     echo "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

echo "Try: claudepool add work && claudepool login work"
