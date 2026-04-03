#!/bin/bash
# Build script for Desktop Agent installer (bundled backend + frontend)
# Usage: ./build.sh [mac|win|all]

set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "==> Copying web frontend..."
rm -rf web
cp -r ../frontend/web .

echo "==> Copying backend code..."
rm -rf backend
mkdir -p backend
cp ../backend/*.py backend/
cp ../backend/*.yaml backend/
cp ../backend/requirements.txt backend/

echo "==> Setting up backend venv..."
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -q
cd "$SCRIPT_DIR"

echo "==> Installing npm dependencies..."
npm install

echo "==> Generating placeholder icons..."
mkdir -p icons

TARGET="${1:-mac}"
echo "==> Building for: $TARGET"

case "$TARGET" in
  mac)  npm run build:mac ;;
  win)  npm run build:win ;;
  all)  npm run build:all ;;
  *)    echo "Usage: ./build.sh [mac|win|all]"; exit 1 ;;
esac

echo ""
echo "==> Build complete! Installers in: $SCRIPT_DIR/dist/"
ls -lh dist/*.dmg dist/*.exe 2>/dev/null || ls -lh dist/ 2>/dev/null
