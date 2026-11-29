"""
ConnectFood - cliente para Windows (sem dependências externas).

Abre o sistema da empresa numa janela própria (Microsoft Edge ou Google Chrome em modo aplicativo).
O endereço é informado uma única vez e fica guardado.

Gerar o .exe:       scripts\\gerar-cliente-exe.bat
Trocar de empresa:  ConnectFood.exe --trocar
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from tkinter import messagebox, simpledialog

DOMINIO = "seudominio.com.br"  # troque pelo seu domínio (código "vidrosul" -> https://vidrosul.seudominio.com.br)
CENTRAL = "https://connectfood-central.onrender.com"  # endereço do seu Central (para links /ir/<chave>)
SISTEMA = "https://connectfood.onrender.com"            # porta de entrada dos sistemas: SISTEMA/ir/<empresa>/
PASTA = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "ConnectFood")
ARQUIVO = os.path.join(PASTA, "config.json")
PERFIL = os.path.join(PASTA, "navegador")  # perfil próprio: não mistura com o navegador pessoal


def montar_url(texto: str) -> str:
    t = texto.strip().rstrip("/")          # não passa para minúsculas: a chave do link /ir/ diferencia maiúsculas
    baixo = t.lower()
    if baixo.startswith("http"):
        return t                          # inclui links https://central/ir/<chave>
    if re.match(r"^[A-Za-z0-9_-]{16}$", t) and any(c.isupper() for c in t):
        return f"{CENTRAL}/ir/{t}"        # só a chave aleatória do cliente
    if "/ir/" in baixo:
        return "https://" + t
    if re.match(r"^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?$", baixo):
        return "http://" + baixo          # rede interna da empresa (sem HTTPS)
    if "." in baixo:
        return "https://" + baixo
    return f"{SISTEMA}/ir/{baixo}"           # só o nome da empresa


def ler_url():
    try:
        with open(ARQUIVO, encoding="utf-8") as f:
            return json.load(f).get("url")
    except (OSError, ValueError):
        return None


def salvar_url(url: str) -> None:
    os.makedirs(PASTA, exist_ok=True)
    with open(ARQUIVO, "w", encoding="utf-8") as f:
        json.dump({"url": url}, f)


def pedir_empresa(root):
    while True:
        t = simpledialog.askstring(
            "ConnectFood",
            "Informe o endereço do sistema da empresa\n(ex.: 192.168.0.10:8000 ou o código da empresa):",
            parent=root)
        if t is None:
            return None
        if t.strip():
            return montar_url(t)


def servidor_acessivel(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=10)
        return True
    except urllib.error.HTTPError:
        return True  # o servidor respondeu (mesmo que com erro): há conexão
    except Exception:
        return False


def achar_navegador():
    bases = (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA"))
    for base in filter(None, bases):
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            caminho = os.path.join(base, rel)
            if os.path.isfile(caminho):
                return caminho
    return shutil.which("msedge") or shutil.which("chrome")


def abrir(url: str) -> None:
    nav = achar_navegador()
    if nav:
        os.makedirs(PERFIL, exist_ok=True)
        subprocess.Popen([nav, f"--app={url}", f"--user-data-dir={PERFIL}", "--no-first-run",
                          "--no-default-browser-check", "--window-size=1280,800"])
    else:
        webbrowser.open(url)  # sem Edge/Chrome: abre no navegador padrão


def main():
    root = tk.Tk()
    root.withdraw()
    if "--trocar" in sys.argv and os.path.exists(ARQUIVO):
        os.remove(ARQUIVO)

    url = ler_url() or pedir_empresa(root)
    if not url:
        return
    while not servidor_acessivel(url):
        if not messagebox.askretrycancel(
                "ConnectFood", f"Não foi possível conectar a\n{url}\n\nVerifique a internet e o servidor e tente novamente."):
            return
    salvar_url(url)
    root.destroy()
    abrir(url)


if __name__ == "__main__":
    main()
