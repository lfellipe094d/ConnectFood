"""
ConnectFood Gateway: a porta de entrada dos sistemas das empresas.

    https://connectfood.onrender.com/ir/<empresa>/   ->   servidor daquela empresa

O gateway não guarda dados. A cada acesso ele pergunta ao Central qual é o servidor da empresa
(com cache curto) e repassa o pedido. Cada empresa continua com o seu próprio servidor e banco.

Variáveis de ambiente:
    CENTRAL_URL              endereço do Central (ex.: https://connectfood-central.onrender.com)
    GATEWAY_TOKEN            segredo compartilhado com o Central (o mesmo nas duas pontas)
    PORT                     porta (o Render define; padrão 8000)
    GATEWAY_CACHE_SEGUNDOS   quanto tempo lembrar o destino de cada empresa (padrão 60)

Usa apenas a biblioteca padrão do Python.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlsplit

CENTRAL_URL = os.getenv("CENTRAL_URL", "").rstrip("/")
TOKEN = os.getenv("GATEWAY_TOKEN", "")
PORT = int(os.getenv("PORT", "8000"))
CACHE_S = int(os.getenv("GATEWAY_CACHE_SEGUNDOS", "60"))
STALE_S = 600       # se o Central cair, usa o último destino conhecido por até 10 minutos
TIMEOUT_S = 75      # o servidor de uma empresa pode demorar a acordar

_cache: dict = {}
_lock = threading.Lock()
_ultimo_erro: dict = {"quando": 0.0, "motivo": ""}

DICAS = {
    "ok": "Tudo certo: o gateway fala com o Central e o token confere.",
    "token_invalido": "O Central recusou o token. O GATEWAY_TOKEN do gateway precisa ser IGUAL ao do Central (nos dois Environments do Render).",
    "central_desatualizado": "O Central respondeu, mas não conhece a consulta do gateway. Publique a versão nova do Central (git push) e confira o CENTRAL_URL.",
    "central_inacessivel": "Não foi possível alcançar o Central. Confira o CENTRAL_URL e se o Central está no ar.",
}


def _classificar(e):
    """Traduz a resposta do Central: 404 com a mensagem da rota = empresa inexistente; 401 = token; outro 404 = Central antigo."""
    corpo = ""
    try:
        corpo = e.read().decode(errors="ignore")
    except Exception:
        pass
    try:
        detalhe = str(json.loads(corpo).get("detail", ""))    # lê o JSON (funciona com acento direto ou codificado)
    except Exception:
        detalhe = corpo
    if e.code == 404 and "Empresa não encontrada" in detalhe:
        return "nao"
    return "token_invalido" if e.code == 401 else "central_desatualizado"


class _SemRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None     # quem repassa as respostas 3xx somos nós


_abrir = urllib.request.build_opener(_SemRedirect).open


def resolver(codigo: str):
    """Pergunta ao Central onde está a empresa. Devolve ('ok', dados), ('nao', None) ou ('falha', None)."""
    agora = time.time()
    with _lock:
        item = _cache.get(codigo)
    if item and agora - item[0] < (min(CACHE_S, 10) if item[1][0] == "nao" else CACHE_S):   # "não encontrada" só vale 10 s: cadastrou a empresa, já funciona
        return item[1]
    try:
        req = urllib.request.Request(f"{CENTRAL_URL}/api/gateway/empresa/{quote(codigo, safe='')}",
                                     headers={"X-Gateway-Token": TOKEN})
        with _abrir(req, timeout=15) as r:
            res = ("ok", json.loads(r.read().decode()))
    except urllib.error.HTTPError as e:
        motivo = _classificar(e)
        res = ("nao", None) if motivo == "nao" else ("falha", motivo)
    except Exception:
        res = ("falha", "central_inacessivel")
    if res[0] == "falha":
        _ultimo_erro.update(quando=agora, motivo=res[1])
        print(f"[AVISO] Consulta ao Central falhou ({res[1]}): {DICAS.get(res[1], '')}", flush=True)
        return item[1] if item and agora - item[0] < STALE_S else res
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[codigo] = (agora, res)
    return res


def pagina(titulo: str, texto: str) -> bytes:
    return (f"<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{titulo}</title><style>body{{font:16px/1.5 system-ui,Segoe UI,sans-serif;background:#f3f4f8;color:#0f172a;display:grid;place-items:center;min-height:100vh;margin:0;padding:20px}}"
            f".c{{background:#fff;border:1px solid #e4e7ef;border-radius:16px;padding:28px;max-width:30rem;box-shadow:0 8px 24px rgba(15,23,42,.06)}}h2{{margin:0 0 8px}}</style></head>"
            f"<body><div class='c'><h2>{titulo}</h2><p>{texto}</p></div></body></html>").encode()


def reescrever_manifesto(corpo: bytes, prefixo: str) -> bytes:
    try:
        m = json.loads(corpo.decode())
        for k in ("start_url", "scope", "id"):
            if isinstance(m.get(k), str) and m[k].startswith("/"):
                m[k] = prefixo + m[k]
        for ic in m.get("icons", []):
            if isinstance(ic.get("src"), str) and ic["src"].startswith("/"):
                ic["src"] = prefixo + ic["src"]
        return json.dumps(m, ensure_ascii=False).encode()
    except Exception:
        return corpo


class H(BaseHTTPRequestHandler):
    server_version = "ConnectFoodGateway"

    def log_message(self, fmt, *args):
        pass

    def _enviar(self, status, corpo=b"", tipo="text/html; charset=utf-8", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _aviso(self, status, titulo, texto):
        self._enviar(status, pagina(titulo, texto), extra={"Cache-Control": "no-store"})

    def tratar(self):
        u = urlsplit(self.path)
        if u.path == "/saude":
            return self._enviar(200, b'{"status":"ok","gateway":true}', "application/json")
        if u.path == "/diagnostico":
            motivo = "central_inacessivel"
            try:
                _abrir(urllib.request.Request(f"{CENTRAL_URL}/api/gateway/empresa/_diagnostico_", headers={"X-Gateway-Token": TOKEN}), timeout=15)
            except urllib.error.HTTPError as e:
                c = _classificar(e)
                motivo = "ok" if c == "nao" else c
            except Exception:
                pass
            corpo = json.dumps({"resultado": motivo, "dica": DICAS[motivo], "central": urlsplit(CENTRAL_URL).netloc or "(CENTRAL_URL não definido)",
                                "token_definido": bool(TOKEN)}, ensure_ascii=False).encode()
            return self._enviar(200, corpo, "application/json; charset=utf-8", {"Cache-Control": "no-store"})
        if u.path == "/":
            return self._aviso(200, "ConnectFood", "Use o link da sua empresa, no formato <b>/ir/nome-da-empresa</b>.")
        m = re.match(r"^/ir/([A-Za-z0-9._-]{2,40})(/.*)?$", u.path)
        if not m:
            return self._aviso(404, "Página não encontrada", "Confira o link da sua empresa.")
        prefixo, resto = f"/ir/{m.group(1)}", m.group(2)
        if resto is None:     # o sistema precisa ser aberto com a barra final para os caminhos relativos funcionarem
            return self._enviar(308, extra={"Location": prefixo + "/" + (f"?{u.query}" if u.query else "")})
        estado, dados = resolver(m.group(1).lower())
        if estado == "falha":
            return self._aviso(502, "Sistema temporariamente indisponível", "Não foi possível localizar a empresa agora. Tente novamente em instantes. Se persistir, avise o fornecedor.")
        if estado == "nao":
            return self._aviso(404, "Empresa não encontrada", "Confira o link ou peça um novo ao fornecedor.")
        if dados.get("status") == "SUSPENSA":
            return self._aviso(403, "Acesso suspenso", "Entre em contato com o fornecedor.")
        destino = (dados.get("url") or "").rstrip("/")
        if not destino:
            return self._aviso(404, "Endereço não configurado", "O endereço do sistema desta empresa ainda não foi cadastrado no Central.")
        if urlsplit(destino).netloc.lower() == (self.headers.get("Host") or "").lower():
            return self._aviso(508, "Configuração incorreta", "O endereço cadastrado para esta empresa aponta para o próprio gateway.")
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n) if n else None
        cab = {k: self.headers[k] for k in ("Authorization", "Content-Type", "Accept", "Accept-Language", "User-Agent",
                                            "If-None-Match", "If-Modified-Since") if self.headers.get(k)}
        cab.update({"X-Forwarded-For": self.client_address[0], "X-Forwarded-Proto": "https", "X-Forwarded-Prefix": prefixo})
        req = urllib.request.Request(destino + resto + (f"?{u.query}" if u.query else ""), data=corpo,
                                     method="GET" if self.command == "HEAD" else self.command, headers=cab)
        try:
            r = _abrir(req, timeout=TIMEOUT_S)
            status, hdrs, dados_resp = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            status, hdrs, dados_resp = e.code, e.headers, e.read()
        except Exception:
            return self._aviso(502, "Sistema indisponível", "O sistema desta empresa não respondeu. Tente novamente em instantes.")
        saida = {k: hdrs[k] for k in ("Content-Disposition", "Cache-Control", "ETag", "Last-Modified") if hdrs.get(k)}
        loc = hdrs.get("Location")
        if loc:
            saida["Location"] = prefixo + loc[len(destino):] if loc.startswith(destino) else (prefixo + loc if loc.startswith("/") else loc)
        if status == 200 and resto.endswith("/manifest.webmanifest"):
            dados_resp = reescrever_manifesto(dados_resp, prefixo)
        self._enviar(status, dados_resp, hdrs.get("Content-Type", "application/octet-stream"), saida)


for _m in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
    setattr(H, f"do_{_m}", lambda self: self.tratar())


if __name__ == "__main__":
    if not CENTRAL_URL or not TOKEN:
        print("[AVISO] Defina CENTRAL_URL e GATEWAY_TOKEN, senão nenhuma empresa será encontrada.")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    print(f"ConnectFood Gateway na porta {PORT} | Central: {CENTRAL_URL or '(não definido)'}")
    srv.serve_forever()
