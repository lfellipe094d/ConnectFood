"use strict";
const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("cg", {
  lerConfig: () => ipcRenderer.invoke("cfg:ler"),
  testar: (url) => ipcRenderer.invoke("cfg:testar", url),
  salvar: (cfg) => ipcRenderer.invoke("cfg:salvar", cfg),
  tentarNovamente: () => ipcRenderer.invoke("app:abrir"),
  alterarServidor: () => ipcRenderer.invoke("app:config"),
});
