// Preload script — runs in renderer context with node access
// Currently minimal; extend if you need IPC between main and renderer
const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("desktopAgent", {
  platform: process.platform,
  version: process.env.npm_package_version || "1.0.0",
});
