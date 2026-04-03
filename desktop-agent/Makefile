.PHONY: setup run-backend run-desktop run-web build-mac build-win build-all

# One-time setup: creates venv and installs all deps
setup:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Start the FastAPI backend (port 8080)
run-backend:
	cd backend && .venv/bin/python server.py

# Launch native macOS desktop window (pywebview)
run-desktop:
	cd backend && .venv/bin/python ../frontend/desktop.py

# Or just open the web UI in your browser
run-web:
	open frontend/web/index.html

# Build macOS installer (.dmg) — bundles backend + frontend as single app
build-mac:
	cd installer && ./build.sh mac

# Build Windows installer (.exe) — bundles backend + frontend as single app
build-win:
	cd installer && ./build.sh win

# Build both platforms
build-all:
	cd installer && ./build.sh all
