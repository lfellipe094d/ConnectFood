"use strict";
// Funções puras (sem Electron), usadas pelo main.js.
const http = require("http");
const https = require("https");

function normalizar(texto) {
  const t = String(texto || "").trim().replace(/\/+$/, "");
  if (!t) return "";
  if (/^https?:\/\//i.test(t)) return t;
  if (/^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$/i.test(t)) return "http://" + t; // rede interna
  return "https://" + t;
}

// Confere se o endereço é mesmo um servidor ConnectFood (rota /saude).
function testar(url, ms = 8000) {
  return new Promise((resolve) => {
    let u;
    try { u = new URL(url.replace(/\/+$/, "") + "/saude"); } catch (e) { return resolve({ ok: false, erro: "Endereço inválido." }); }
    const lib = u.protocol === "https:" ? https : http;
    const req = lib.get(u, { timeout: ms }, (resp) => {
      let corpo = "";
      resp.on("data", (d) => (corpo += d));
      resp.on("end", () => {
        try {
          const j = JSON.parse(corpo);
          resolve({ ok: resp.statusCode === 200 && j.status === "ok", empresa: j.empresa || "", versao: j.versao || "",
                    suspenso: !!j.suspenso, erro: resp.statusCode === 200 ? "" : "Servidor respondeu " + resp.statusCode });
        } catch (e) {
          resolve({ ok: false, erro: "Esse endereço não parece ser um servidor ConnectFood." });
        }
      });
    });
    req.on("error", (e) => resolve({ ok: false, erro: e.code === "ENOTFOUND" ? "Endereço não encontrado." : (e.code === "ECONNREFUSED" ? "Servidor desligado ou porta errada." : e.message) }));
    req.on("timeout", () => { req.destroy(); resolve({ ok: false, erro: "Tempo esgotado (sem resposta)." }); });
  });
}

module.exports = { normalizar, testar };
