"use strict";
/*
 * ConnectFood – aplicativo para Windows (Electron: traz o próprio navegador, não usa Edge nem Chrome).
 * Dois modos:
 *   remoto: abre um servidor existente (Render ou rede da empresa)
 *   local : inicia o ConnectFood-Servidor.exe que vem dentro do instalador completo e abre em 127.0.0.1
 */
const { app, BrowserWindow, Menu, dialog, ipcMain, session, shell } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const { normalizar, testar } = require("./util");

const PORTA = 8000;
let win = null;
let servidor = null;
let urlAtual = "";

const pagina = (nome) => path.join(__dirname, "pages", nome);
const arquivoCfg = () => path.join(app.getPath("userData"), "config.json");

function lerCfg() {
  for (const f of [arquivoCfg(), path.join(__dirname, "config-padrao.json")]) {
    try { return JSON.parse(fs.readFileSync(f, "utf8")); } catch (e) { /* tenta o próximo */ }
  }
  return {};
}
function salvarCfg(c) {
  fs.mkdirSync(path.dirname(arquivoCfg()), { recursive: true });
  fs.writeFileSync(arquivoCfg(), JSON.stringify(c, null, 2));
}
const exeServidor = () => {
  const p = path.join(process.resourcesPath || "", "servidor", "ConnectFood-Servidor.exe");
  return fs.existsSync(p) ? p : null;
};

async function iniciarServidorLocal(cfg) {
  const exe = exeServidor();
  if (!exe) throw new Error("Este instalador não inclui o servidor. Use o instalador completo ou conecte a um servidor existente.");
  const url = `http://127.0.0.1:${PORTA}`;
  if ((await testar(url, 1500)).ok) return url; // já está rodando
  const dados = path.join(app.getPath("userData"), "dados");
  fs.mkdirSync(dados, { recursive: true });
  servidor = spawn(exe, [], {
    env: { ...process.env, DATA_DIR: dados, PORT: String(PORTA), HOST: cfg.compartilhar ? "0.0.0.0" : "127.0.0.1" },
    windowsHide: true, stdio: "ignore",
  });
  servidor.on("exit", () => { servidor = null; });
  for (let i = 0; i < 40; i++) {
    if ((await testar(url, 1500)).ok) return url;
    await new Promise((r) => setTimeout(r, 750));
  }
  throw new Error("O servidor local não respondeu a tempo.");
}
function pararServidor() {
  if (servidor && servidor.pid) {
    try { spawn("taskkill", ["/pid", String(servidor.pid), "/f", "/t"], { windowsHide: true }); } catch (e) { /* ignora */ }
  }
  servidor = null;
}

const mostrarConfig = () => win.loadFile(pagina("config.html"));
const mostrarOffline = (url, erro) => win.loadFile(pagina("offline.html"), { query: { url: url || "", erro: erro || "" } });

async function abrirSistema() {
  const cfg = lerCfg();
  if (!cfg.modo || (cfg.modo === "remoto" && !cfg.url) || (cfg.modo === "local" && !exeServidor())) return mostrarConfig();
  try {
    let url = cfg.url;
    if (cfg.modo === "local") {
      await win.loadFile(pagina("carregando.html"));
      url = await iniciarServidorLocal(cfg);
    } else {
      const r = await testar(url, 8000);
      if (!r.ok) return mostrarOffline(url, r.erro);
    }
    urlAtual = url;
    await win.loadURL(url);
  } catch (e) {
    mostrarOffline(cfg.url || `http://127.0.0.1:${PORTA}`, e.message);
  }
}

function criarJanela() {
  win = new BrowserWindow({
    width: 1366, height: 850, minWidth: 900, minHeight: 600, backgroundColor: "#f1f5f9", title: "ConnectFood",
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  // Etiquetas e comprovantes abrem em janelas internas (about:blank/blob); links externos (Google Maps) no navegador do Windows.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url === "about:blank" || url.startsWith("blob:") || (urlAtual && url.startsWith(urlAtual))) {
      return { action: "allow", overrideBrowserWindowOptions: { width: 520, height: 760, autoHideMenuBar: true } };
    }
    if (/^https?:/i.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("did-fail-load", (_e, codigo, descricao, urlFalha, principal) => {
    if (principal && codigo !== -3 && /^https?:/i.test(urlFalha)) mostrarOffline(urlFalha, descricao);
  });
}

function criarMenu() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: "Arquivo", submenu: [
      { label: "Alterar servidor…", accelerator: "CmdOrCtrl+Shift+S", click: mostrarConfig },
      { label: "Recarregar", accelerator: "F5", click: () => win.webContents.reload() },
      { type: "separator" }, { role: "quit", label: "Sair" } ] },
    { label: "Exibir", submenu: [
      { role: "togglefullscreen", label: "Tela cheia" }, { role: "zoomIn", label: "Aumentar" },
      { role: "zoomOut", label: "Diminuir" }, { role: "resetZoom", label: "Tamanho normal" },
      { type: "separator" }, { role: "toggleDevTools", label: "Ferramentas de diagnóstico" } ] },
    { label: "Ajuda", submenu: [ { label: "Sobre o ConnectFood", click: () => dialog.showMessageBox(win, {
      type: "info", title: "ConnectFood", message: `ConnectFood ${app.getVersion()}`,
      detail: `Servidor: ${urlAtual || "não conectado"}` }) } ] },
  ]));
}

ipcMain.handle("cfg:ler", () => ({ ...lerCfg(), temLocal: !!exeServidor() }));
ipcMain.handle("cfg:testar", async (_e, texto) => { const url = normalizar(texto); return { ...(await testar(url)), url }; });
ipcMain.handle("cfg:salvar", (_e, c) => {
  salvarCfg({ modo: c.modo === "local" ? "local" : "remoto", url: normalizar(c.url), compartilhar: !!c.compartilhar });
  pararServidor();
  return abrirSistema();
});
ipcMain.handle("app:abrir", () => abrirSistema());
ipcMain.handle("app:config", () => mostrarConfig());

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.on("before-quit", pararServidor);
  app.on("window-all-closed", () => app.quit());
  app.whenReady().then(() => {
    app.setAppUserModelId("com.connectfood.desktop");
    session.defaultSession.setPermissionRequestHandler((_wc, permissao, cb) => cb(["geolocation", "notifications"].includes(permissao)));
    criarMenu();
    criarJanela();
    abrirSistema();
  });
}
