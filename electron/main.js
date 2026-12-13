/**
 * Electron main process — thin desktop shell only.
 *
 * Responsibilities (per docs/architecture.md and AGENTS.md):
 *  - create the application window,
 *  - spawn the FastAPI backend and wait for it to become healthy,
 *  - keep processing in the background: closing the window hides to the
 *    system tray (roadmap 14.3) instead of quitting, and the tray tooltip
 *    reports active jobs; only an explicit Quit stops the backend,
 *  - expose a minimal, safe IPC bridge via the preload script,
 *  - shut the backend down cleanly.
 *
 * No business logic lives here.
 */

const { app, BrowserWindow, Menu, Tray, dialog, ipcMain, nativeImage } = require('electron');
const { spawn } = require('node:child_process');
const path = require('node:path');
const process = require('node:process');

const REPO_ROOT = path.resolve(__dirname, '..');
const BACKEND_DIR = path.join(REPO_ROOT, 'backend');
const BACKEND_PORT = Number(process.env.LONGVID_PORT || 8790);
const API_BASE = `http://127.0.0.1:${BACKEND_PORT}`;
const VITE_ORIGIN = 'http://127.0.0.1:5173';
const HEALTH_URL = `${API_BASE}/api/health`;
const STARTUP_TIMEOUT_MS = 60000;
const POLL_INTERVAL_MS = 500;
const TRAY_POLL_INTERVAL_MS = 5000;

let backendProcess = null;
let mainWindow = null;
let tray = null;
let trayPollTimer = null;
// True only for an explicit quit (tray Quit or OS shutdown) — closing the
// window hides to the tray so background processing keeps running (14.3).
let isQuitting = false;

/** Candidate interpreters, in preference order: project venv, then system python. */
function pythonCandidates() {
  if (process.platform === 'win32') {
    return [
      path.join(BACKEND_DIR, '.venv', 'Scripts', 'python.exe'),
      path.join(BACKEND_DIR, '.venv', 'Scripts', 'python'),
      'python',
    ];
  }
  return [path.join(BACKEND_DIR, '.venv', 'bin', 'python'), 'python3'];
}

function spawnBackendProcess(command, args, options, label) {
  const child = spawn(command, args, options);
  child.on('error', (error) => console.error('[backend] failed to launch:', error.message));
  child.stdout.on('data', (chunk) => console.log(`[backend] ${chunk}`.trimEnd()));
  child.stderr.on('data', (chunk) => console.error(`[backend] ${chunk}`.trimEnd()));
  console.log(`[backend] launched with ${label}`);
  return child;
}

function spawnBackend() {
  if (app.isPackaged) {
    // Packaged build: launch the PyInstaller-frozen backend shipped as an
    // extra resource, with writable data under the OS app-data folder
    // (roadmap 20 packaging). The exe binds 127.0.0.1 only, like dev.
    const executableName = process.platform === 'win32' ? 'longvid-backend.exe' : 'longvid-backend';
    const executable = path.join(process.resourcesPath, 'backend', executableName);
    const dataDir = path.join(app.getPath('userData'), 'data');
    try {
      return spawnBackendProcess(
        executable,
        [],
        {
          env: {
            ...process.env,
            LONGVID_PORT: String(BACKEND_PORT),
            LONGVID_DATA_DIR: dataDir,
            // Serve the renderer from the backend (web mode): the Vite build
            // uses absolute /assets paths that cannot resolve under file://.
            LONGVID_WEB_ENABLED: 'true',
            LONGVID_WEB_DIST_DIR: path.join(process.resourcesPath, 'frontend', 'dist'),
          },
          stdio: ['ignore', 'pipe', 'pipe'],
        },
        executable,
      );
    } catch (error) {
      console.error('[backend] could not launch packaged backend:', error.message);
      return null;
    }
  }
  for (const interpreter of pythonCandidates()) {
    try {
      return spawnBackendProcess(
        interpreter,
        ['-m', 'app.main'],
        {
          cwd: BACKEND_DIR,
          env: { ...process.env, LONGVID_PORT: String(BACKEND_PORT) },
          stdio: ['ignore', 'pipe', 'pipe'],
        },
        interpreter,
      );
    } catch (error) {
      console.error(`[backend] could not use ${interpreter}:`, error.message);
    }
  }
  return null;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitFor(url, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url);
      if (response.ok) return true;
    } catch {
      // not up yet
    }
    await sleep(POLL_INTERVAL_MS);
  }
  return false;
}

function showWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) {
    createWindow();
    return;
  }
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function quitApp() {
  isQuitting = true;
  if (trayPollTimer) clearInterval(trayPollTimer);
  if (tray) {
    tray.destroy();
    tray = null;
  }
  app.quit();
}

/** Tray tooltip reflects live job counts so background work is visible (14.3). */
async function refreshTrayTooltip() {
  if (!tray) return;
  try {
    const response = await fetch(`${API_BASE}/api/jobs/summary`);
    if (!response.ok) return;
    const { active } = await response.json();
    tray.setToolTip(
      active > 0
        ? `LongVid — processing in the background (${active} active job${active === 1 ? '' : 's'})`
        : 'LongVid — idle',
    );
  } catch {
    // Backend restarting; keep the previous tooltip.
  }
}

function createTray() {
  const iconPath = path.join(__dirname, 'assets', 'tray.png');
  const icon = nativeImage.createFromPath(iconPath);
  tray = new Tray(icon.isEmpty() ? nativeImage.createEmpty() : icon);
  tray.setToolTip('LongVid');
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: 'Open LongVid', click: showWindow },
      { type: 'separator' },
      { label: 'Quit LongVid', click: quitApp },
    ]),
  );
  tray.on('click', () => {
    if (mainWindow && mainWindow.isVisible() && !mainWindow.isMinimized()) {
      mainWindow.hide();
    } else {
      showWindow();
    }
  });
  void refreshTrayTooltip();
  trayPollTimer = setInterval(() => void refreshTrayTooltip(), TRAY_POLL_INTERVAL_MS);
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    title: 'LongVid',
    backgroundColor: '#0f1115',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      // Job polling in the renderer must not throttle while hidden in the tray.
      backgroundThrottling: false,
    },
  });

  // Closing the window hides to the tray; processing continues in the
  // backend. Only an explicit quit (isQuitting) actually closes the app.
  mainWindow.on('close', (event) => {
    if (!isQuitting && tray) {
      event.preventDefault();
      mainWindow.hide();
    }
  });

  const startUrl = process.env.VITE_DEV_SERVER_URL || VITE_ORIGIN;

  if (!app.isPackaged) {
    // Dev: wait for the Vite dev server (started by the root `npm run dev`).
    waitFor(startUrl, 30000).then((ready) => {
      if (ready) mainWindow.loadURL(startUrl);
      else mainWindow.loadURL('data:text/html,<h1>LongVid</h1><p>Vite dev server did not start.</p>');
    });
  } else {
    // Packaged: load the UI from the backend's web mode (spawned above with
    // LONGVID_WEB_ENABLED). Absolute /assets paths in the Vite build cannot
    // resolve under file:// — serving over http://127.0.0.1 fixes the blank
    // window and gives correct SPA deep-linking for free.
    mainWindow.loadURL(API_BASE);
  }
}

app.whenReady().then(async () => {
  ipcMain.handle('longvid:get-backend-url', () => API_BASE);
  ipcMain.handle('longvid:choose-video', async () => {
    // Native file dialog; the backend validates and copies the file into the
    // project workspace, so no untrusted path is ever executed.
    const result = await dialog.showOpenDialog(mainWindow ?? undefined, {
      title: 'Import video',
      properties: ['openFile'],
      filters: [{ name: 'Video', extensions: ['mp4', 'mov', 'mkv', 'webm', 'avi'] }],
    });
    return result.canceled ? null : result.filePaths[0];
  });
  ipcMain.handle('longvid:choose-directory', async () => {
    // Native directory picker for watched folders; the backend validates the
    // path before it is ever stored or polled.
    const result = await dialog.showOpenDialog(mainWindow ?? undefined, {
      title: 'Watch folder',
      properties: ['openDirectory'],
    });
    return result.canceled ? null : result.filePaths[0];
  });

  backendProcess = spawnBackend();
  const healthy = backendProcess ? await waitFor(HEALTH_URL, STARTUP_TIMEOUT_MS) : false;
  if (!healthy) {
    console.warn('[backend] did not report healthy in time; continuing anyway.');
  }

  // Tray enables close-to-tray background processing; if it cannot be
  // created, closing the window keeps the previous quit behavior.
  try {
    createTray();
  } catch (error) {
    console.warn('[tray] unavailable:', error.message);
    tray = null;
  }

  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  // With a tray, the app lives on in the background after the window is
  // hidden/closed; without one, fall back to quitting.
  if (!tray) {
    app.quit();
  }
});

app.on('before-quit', () => {
  isQuitting = true;
  if (trayPollTimer) clearInterval(trayPollTimer);
  if (tray) {
    tray.destroy();
    tray = null;
  }
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
});
