#!/usr/bin/env bash
# Installs claudepool (CLI + GUI) into ~/.local/share/claudepool, with thin
# launcher shims in ~/.local/bin.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE_DIR="$HOME/.local/share/claudepool"
BIN_DIR="$HOME/.local/bin"

mkdir -p "$SHARE_DIR" "$BIN_DIR"
cp -r "$SRC_DIR/bin" "$SRC_DIR/lib" "$SRC_DIR/gui" "$SHARE_DIR/"
chmod +x "$SHARE_DIR/bin/claudepool" "$SHARE_DIR/bin/claudepool-statusline" "$SHARE_DIR/gui/claudepool-gui"

cat > "$BIN_DIR/claudepool" <<EOF
#!/usr/bin/env bash
exec python3 "$SHARE_DIR/bin/claudepool" "\$@"
EOF
chmod +x "$BIN_DIR/claudepool"

cat > "$BIN_DIR/claudepool-gui" <<EOF
#!/usr/bin/env bash
exec python3 "$SHARE_DIR/gui/claudepool-gui" "\$@"
EOF
chmod +x "$BIN_DIR/claudepool-gui"

cat > "$BIN_DIR/claudepool-statusline" <<EOF
#!/usr/bin/env bash
exec python3 "$SHARE_DIR/bin/claudepool-statusline" "\$@"
EOF
chmod +x "$BIN_DIR/claudepool-statusline"

echo "Installed: $BIN_DIR/claudepool, $BIN_DIR/claudepool-gui, $BIN_DIR/claudepool-statusline"
echo "(files live in $SHARE_DIR)"

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "Note: $BIN_DIR is not on your PATH. Add it in your shell rc, e.g.:"
     echo "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

echo
echo "GUI needs Tkinter's system package (e.g. 'tk' on Arch, 'python3-tk' on Debian/Ubuntu)."
echo "Try: claudepool-gui    (or: claudepool add work && claudepool login work)"
