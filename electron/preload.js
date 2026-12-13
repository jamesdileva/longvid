/**
 * Preload script — the only bridge between the renderer and the main process.
 * Business logic never crosses this boundary; only safe, explicit handles.
 */

const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('longvid', {
  /** Base URL of the local backend, e.g. http://127.0.0.1:8790 */
  getBackendBaseUrl: () => ipcRenderer.invoke('longvid:get-backend-url'),
  /** Open the native video file dialog; resolves to a path or null. */
  chooseVideo: () => ipcRenderer.invoke('longvid:choose-video'),
  /** Open the native directory picker for watched folders; resolves to a path or null. */
  chooseDirectory: () => ipcRenderer.invoke('longvid:choose-directory'),
  /** Absolute filesystem path for a dropped File (drag-and-drop import, 17.1 polish). */
  filePathForFile: (file) => webUtils.getPathForFile(file),
  platform: process.platform,
});
