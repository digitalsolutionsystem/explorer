#!/bin/bash
# FileVault — simple start script
# Usage: ./start.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$EUID" -ne 0 ]; then
  echo "Menjalankan ulang dengan sudo..."
  exec sudo node "$SCRIPT_DIR/server.js"
else
  node "$SCRIPT_DIR/server.js"
fi
