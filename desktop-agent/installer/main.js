const { app, BrowserWindow, Menu, dialog } = require("electron");
const path = require("path");
const { spawn, execSync } = require("child_process");
const fs = require("fs");
const http = require("http");

const BACKEND_PORT = 8080;
const BACKEND_URL = `http://localhost:${BACKEND_PORT}`;
let mainWindow;
let backendProcess = null;

// --- Paths ---

function getBackendPath() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "backend");
  }
  return path.join(__dirname, "backend");
}

function getVenvPath() {
  // Store venv in user data dir so it persists and has correct paths
  return path.join(app.getPath("userData"), "python-venv");
}

function getVenvPython() {
  const venv = getVenvPath();
  return process.platform === "win32"
    ? path.join(venv, "Scripts", "python.exe")
    : path.join(venv, "bin", "python3");
}

function findSystemPython() {
  const { spawnSync } = require("child_process");
  // Search common locations explicitly — packaged apps may not have full PATH
  const searchPaths = [
    "/opt/homebrew/bin/python3",
    "/opt/homebrew/bin/python3.13",
    "/opt/homebrew/bin/python3.12",
    "/opt/homebrew/bin/python3.11",
    "/usr/local/bin/python3",
    "/usr/local/bin/python3.13",
    "/usr/local/bin/python3.12",
    "/usr/local/bin/python3.11",
    ...(process.env.HOME ? [
      path.join(process.env.HOME, ".pyenv", "shims", "python3"),
    ] : []),
    "python3",
    "python",
  ];
  if (process.platform === "win32") {
    searchPaths.unshift("python.exe", "python3.exe");
  }

  for (const cmd of searchPaths) {
    try {
      const result = spawnSync(cmd, ["--version"], { timeout: 5000, encoding: "utf-8" });
      if (result.status === 0) {
        const version = (result.stdout || "").trim();
        const match = version.match(/Python (\d+)\.(\d+)/);
        if (match) {
          const major = parseInt(match[1]);
          const minor = parseInt(match[2]);
          if (major >= 3 && minor >= 11) {
            console.log(`Found suitable Python: ${cmd} (${version})`);
            return cmd;
          }
          console.log(`Skipping ${cmd}: ${version} (need 3.11+)`);
        }
      }
    } catch {}
  }
  return null;
}

// --- Venv setup ---

function ensureVenv() {
  const venvDir = getVenvPath();
  const venvPy = getVenvPython();
  const backendDir = getBackendPath();
  const reqFile = path.join(backendDir, "requirements.txt");
  const stampFile = path.join(venvDir, ".installed");

  // If venv exists and deps are installed, skip
  if (fs.existsSync(venvPy) && fs.existsSync(stampFile)) {
    console.log("Venv already set up at", venvDir);
    return;
  }

  const sysPython = findSystemPython();
  if (!sysPython) {
    throw new Error(
      "Python 3.11+ not found on your system.\n" +
      "Please install Python from https://www.python.org/downloads/"
    );
  }

  console.log(`Setting up venv at ${venvDir} using ${sysPython}...`);

  // Create venv — use spawnSync with args array to handle paths with spaces
  if (!fs.existsSync(venvPy)) {
    const { spawnSync } = require("child_process");
    const venvResult = spawnSync(sysPython, ["-m", "venv", venvDir], { stdio: "inherit" });
    if (venvResult.status !== 0) {
      throw new Error("Failed to create Python virtual environment");
    }
  }

  // Install dependencies
  console.log("Installing Python dependencies (first launch only)...");
  const pip = process.platform === "win32"
    ? path.join(venvDir, "Scripts", "pip.exe")
    : path.join(venvDir, "bin", "pip3");

  const { spawnSync } = require("child_process");
  const pipResult = spawnSync(pip, ["install", "-r", reqFile, "-q"], {
    stdio: ["ignore", "pipe", "pipe"],
    timeout: 300000,
  });
  if (pipResult.status !== 0) {
    const stderr = (pipResult.stderr || "").toString().trim();
    throw new Error(`pip install failed (exit code ${pipResult.status}):\n${stderr.slice(-500)}`);
  }

  // Write stamp file
  fs.writeFileSync(stampFile, new Date().toISOString());
  console.log("Venv setup complete");
}

// --- Backend lifecycle ---

function startBackend() {
  return new Promise((resolve, reject) => {
    const backendDir = getBackendPath();
    const pythonCmd = getVenvPython();

    console.log(`Starting backend: ${pythonCmd} server.py in ${backendDir}`);

    backendProcess = spawn(pythonCmd, ["server.py"], {
      cwd: backendDir,
      env: { ...process.env, PYTHONUNBUFFERED: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    });

    backendProcess.stdout.on("data", (d) => console.log(`[backend] ${d.toString().trim()}`));
    backendProcess.stderr.on("data", (d) => console.error(`[backend] ${d.toString().trim()}`));
    backendProcess.on("error", (err) => { console.error("Spawn error:", err); reject(err); });
    backendProcess.on("exit", (code) => { console.log(`Backend exited: ${code}`); backendProcess = null; });

    let attempts = 0;
    const poll = setInterval(() => {
      attempts++;
      http.get(`${BACKEND_URL}/health`, (res) => {
        if (res.statusCode === 200) { clearInterval(poll); console.log("Backend ready"); resolve(); }
      }).on("error", () => {
        if (attempts >= 60) { clearInterval(poll); reject(new Error("Backend failed to start within 30 seconds")); }
      });
    }, 500);
  });
}

function stopBackend() {
  if (!backendProcess) return;
  console.log("Stopping backend...");
  if (process.platform === "win32") {
    spawn("taskkill", ["/pid", backendProcess.pid.toString(), "/f", "/t"]);
  } else {
    backendProcess.kill("SIGTERM");
    setTimeout(() => { if (backendProcess) backendProcess.kill("SIGKILL"); }, 3000);
  }
  backendProcess = null;
}

// --- Window ---

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 800, height: 650, minWidth: 550, minHeight: 450,
    title: "Desktop Agent",
    titleBarStyle: "hiddenInset",
    trafficLightPosition: { x: 12, y: 12 },
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true, nodeIntegration: false,
    },
    backgroundColor: "#121218",
    show: false,
  });
  mainWindow.loadFile(path.join(__dirname, "web", "index.html"));
  mainWindow.once("ready-to-show", () => mainWindow.show());

  const template = [
    { label: "Desktop Agent", submenu: [
      { role: "about" }, { type: "separator" },
      { label: "Check Backend", click: checkBackendHealth },
      { label: "Restart Backend", click: restartBackend },
      { type: "separator" }, { role: "quit" },
    ]},
    { label: "Edit", submenu: [
      { role: "undo" }, { role: "redo" }, { type: "separator" },
      { role: "cut" }, { role: "copy" }, { role: "paste" }, { role: "selectAll" },
    ]},
    { label: "View", submenu: [
      { role: "reload" }, { role: "toggleDevTools" }, { type: "separator" },
      { role: "zoomIn" }, { role: "zoomOut" }, { role: "resetZoom" },
    ]},
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
  mainWindow.on("closed", () => { mainWindow = null; });
}

async function checkBackendHealth() {
  try {
    const r = await fetch(`${BACKEND_URL}/health`);
    const d = await r.json();
    dialog.showMessageBox(mainWindow, { type: "info", title: "Backend", message: d.status === "ok" ? "Running" : "Issue" });
  } catch { dialog.showMessageBox(mainWindow, { type: "warning", title: "Backend", message: "Cannot reach backend" }); }
}

async function restartBackend() {
  stopBackend();
  try { await startBackend(); if (mainWindow) mainWindow.reload(); }
  catch (e) { dialog.showErrorBox("Backend Error", e.message); }
}

// --- App lifecycle ---

app.whenReady().then(async () => {
  try {
    ensureVenv();
    await startBackend();
    createWindow();
  } catch (err) {
    dialog.showErrorBox(
      "Startup Error",
      `${err.message}\n\nMake sure Python 3.11+ is installed.`
    );
    app.quit();
  }
});

app.on("window-all-closed", () => { stopBackend(); if (process.platform !== "darwin") app.quit(); });
app.on("before-quit", () => stopBackend());
app.on("activate", () => { if (!mainWindow) createWindow(); });
