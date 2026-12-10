#!/usr/bin/env bash
set -euo pipefail

PLIST_PATH="$HOME/Library/LaunchAgents/com.user.dailytodoreminder.plist"
if [ -f "$PLIST_PATH" ]; then
  launchctl unload "$PLIST_PATH" 2>/dev/null || true
  rm -f "$PLIST_PATH"
  echo "已移除 macOS launchd 排程：$PLIST_PATH"
else
  echo "找不到排程設定：$PLIST_PATH"
fi
