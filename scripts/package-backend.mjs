#!/usr/bin/env node
/**
 * Freeze the Python backend into a single executable with PyInstaller
 * (roadmap 20 packaging). Output: backend/dist/longvid-backend[.exe].
 *
 * Requires the packaging extra: backend\.venv\Scripts\pip install -e backend[packaging]
 * Optional engines (faster-whisper, OpenCV) are included only if installed
 * in the venv when this runs — install backend[whisper,vision] first for a
 * fully-featured packaged build.
 */

import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const backendDir = path.join(repoRoot, 'backend');

const venvPython =
  process.platform === 'win32'
    ? path.join(backendDir, '.venv', 'Scripts', 'python.exe')
    : path.join(backendDir, '.venv', 'bin', 'python');
const interpreter = fs.existsSync(venvPython)
  ? venvPython
  : process.platform === 'win32'
    ? 'python'
    : 'python3';

const result = spawnSync(
  interpreter,
  [
    '-m',
    'PyInstaller',
    '--noconfirm',
    '--clean',
    '--onefile',
    '--name',
    'longvid-backend',
    '--distpath',
    'dist',
    '--workpath',
    path.join('build', 'pyinstaller'),
    '--specpath',
    'build',
    'launcher.py',
  ],
  { cwd: backendDir, stdio: 'inherit' },
);

if (result.status !== 0) {
  console.error(`[package-backend] PyInstaller failed with exit code ${result.status}`);
}
process.exit(result.status ?? 1);
