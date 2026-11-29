# Teste do gateway com uma empresa e um Central de mentira (não precisa de internet nem de dependências).
import json, os, sys, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.update(GATEWAY_TOKEN="tok-teste", GATEWAY_CACHE_SEGUNDOS="0")
def servir(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start(); return s, s.server_address[1]
class Empresa(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def responder(self, st, corpo, tipo="application/json", extra=None):
        self.send_response(st); self.send_header("Content-Type", tipo); self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(corpo)
    def tudo(self):
        n = int(self.headers.get("Content-Length") or 0); corpo = self.rfile.read(n).decode() if n else ""
        if self.path == "/": return self.responder(200, b"<html>sistema da empresa</html>", "text/html")
        if self.path == "/manifest.webmanifest": return self.responder(200, json.dumps({"start_url": "/", "scope": "/", "icons": [{"src": "/icon.svg"}]}).encode())
        if self.path == "/redir": return self.responder(302, b"", extra={"Location": "/saude"})
        if self.path.startswith("/api/v1/eco"):
            return self.responder(200, json.dumps({"corpo": corpo, "auth": self.headers.get("Authorization"), "suporte": self.headers.get("X-Suporte-Token"), "metodo": self.command, "caminho": self.path, "prefixo": self.headers.get("X-Forwarded-Prefix")}).encode())
        self.responder(404, b'{"detail":"Not Found"}')
    do_GET = do_POST = do_PATCH = tudo
emp, porta_emp = servir(Empresa)
global_gw = {}
estado_central = {"modo": "novo"}
class Central(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.headers.get("X-Gateway-Token") != "tok-teste": self.send_response(401); self.end_headers(); return
        cod = self.path.rsplit("/", 1)[-1]
        tabela = {"abc": {"url": f"http://127.0.0.1:{porta_emp}", "status": "ATIVA"}, "sus": {"url": f"http://127.0.0.1:{porta_emp}", "status": "SUSPENSA"},
                  "off": {"url": "http://127.0.0.1:9", "status": "ATIVA"}, "sem": {"url": "", "status": "ATIVA"}, "loop": {"url": global_gw.get("url", ""), "status": "ATIVA"}}
        if estado_central["modo"] == "antigo":     # Central sem a rota nova: 404 genérico do FastAPI
            c = b'{"detail":"Not Found"}'; self.send_response(404); self.send_header("Content-Length", str(len(c))); self.end_headers(); self.wfile.write(c); return
        if cod not in tabela:
            c = json.dumps({"detail": "Empresa não encontrada."}).encode(); self.send_response(404); self.send_header("Content-Length", str(len(c))); self.end_headers(); self.wfile.write(c); return
        corpo = json.dumps(tabela[cod]).encode(); self.send_response(200); self.send_header("Content-Length", str(len(corpo))); self.end_headers(); self.wfile.write(corpo)
cen, porta_cen = servir(Central)
os.environ["CENTRAL_URL"] = f"http://127.0.0.1:{porta_cen}"
import gateway
gw, porta_gw = servir(gateway.H); global_gw["url"] = f"http://127.0.0.1:{porta_gw}"; B = global_gw["url"]
class NoRed(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
abrir = urllib.request.build_opener(NoRed).open
def req(caminho, metodo="GET", corpo=None, cab=None):
    r = urllib.request.Request(B + caminho, data=corpo, method=metodo, headers=cab or {})
    try:
        with abrir(r, timeout=10) as x: return x.status, dict(x.headers), x.read().decode()
    except urllib.error.HTTPError as e: return e.code, dict(e.headers), e.read().decode()
ok = True
def conferir(nome, cond, extra=""):
    global ok; ok &= bool(cond); print(("OK    " if cond else "FALHOU"), nome, extra)
s, h, b = req("/saude"); conferir("saúde do gateway", s == 200)
s, h, b = req("/ir/abc"); conferir("sem barra final -> 308 para /ir/abc/", s == 308 and h["Location"] == "/ir/abc/")
s, h, b = req("/ir/ABC?x=1"); conferir("maiúsculas e query preservadas", s == 308 and h["Location"] == "/ir/ABC/?x=1")
s, h, b = req("/ir/abc/"); conferir("abre o sistema da empresa", s == 200 and "sistema da empresa" in b)
s, h, b = req("/ir/abc/api/v1/eco?a=2", "POST", b'{"k":1}', {"Content-Type": "application/json", "Authorization": "Bearer xyz", "X-Suporte-Token": "segredo"}); d = json.loads(b)
conferir("POST repassado com corpo, Authorization e query", s == 200 and d["corpo"] == '{"k":1}' and d["auth"] == "Bearer xyz" and d["caminho"] == "/api/v1/eco?a=2")
conferir("X-Suporte-Token NÃO é repassado", d["suporte"] is None)
conferir("prefixo informado ao servidor", d["prefixo"] == "/ir/abc")
s, h, b = req("/ir/abc/manifest.webmanifest"); m = json.loads(b); conferir("manifesto reescrito", m["start_url"] == "/ir/abc/" and m["scope"] == "/ir/abc/" and m["icons"][0]["src"] == "/ir/abc/icon.svg", str(m["start_url"]))
s, h, b = req("/ir/abc/redir"); conferir("redirecionamento do servidor reescrito", s == 302 and h["Location"] == "/ir/abc/saude")
s, h, b = req("/ir/abc/nao-existe"); conferir("404 do servidor é repassado", s == 404 and "Not Found" in b)
s, h, b = req("/ir/sus/"); conferir("empresa suspensa -> 403", s == 403)
s, h, b = req("/ir/nope/"); conferir("empresa inexistente -> 404", s == 404)
s, h, b = req("/ir/sem/"); conferir("sem endereço cadastrado -> 404", s == 404)
s, h, b = req("/ir/off/"); conferir("servidor da empresa fora do ar -> 502", s == 502)
s, h, b = req("/ir/loop/"); conferir("endereço apontando para o gateway -> 508", s == 508)
s, h, b = req("/qualquer"); conferir("caminho fora de /ir -> 404", s == 404)
gateway.TOKEN = "errado"
s, h, b = req("/ir/novo/"); conferir("token errado + empresa nunca vista -> 502", s == 502)
s, h, b = req("/ir/abc/"); conferir("Central recusa, mas empresa já conhecida continua abrindo (cache de emergência)", s == 200)
gateway.TOKEN = "tok-teste"
s, h, b = req("/diagnostico"); d = json.loads(b); conferir("diagnóstico: tudo certo", d["resultado"] == "ok", d["resultado"])
gateway.TOKEN = "errado"; s, h, b = req("/diagnostico"); conferir("diagnóstico: token diferente", json.loads(b)["resultado"] == "token_invalido"); gateway.TOKEN = "tok-teste"
estado_central["modo"] = "antigo"
s, h, b = req("/ir/outra/"); conferir("Central antigo NÃO vira 'empresa não encontrada' (502)", s == 502 and "não encontrada" not in b.lower())
s, h, b = req("/diagnostico"); conferir("diagnóstico: Central desatualizado", json.loads(b)["resultado"] == "central_desatualizado")
estado_central["modo"] = "novo"
s, h, b = req("/ir/inexistente/"); conferir("empresa inexistente continua dando 404", s == 404 and "não encontrada" in b.lower())
gateway.CENTRAL_URL = "http://127.0.0.1:9"; s, h, b = req("/diagnostico"); conferir("diagnóstico: Central inacessível", json.loads(b)["resultado"] == "central_inacessivel")
print("\nTUDO CERTO" if ok else "\nHÁ FALHAS"); sys.exit(0 if ok else 1)
