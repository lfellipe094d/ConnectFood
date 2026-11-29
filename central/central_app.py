r"""
ConnectFood Central - programa para Windows (.exe).

Inicia o painel do fornecedor neste computador e abre no navegador. Mostra uma janelinha de controle
(abrir painel, ver a senha, abrir a pasta de dados, encerrar). Fechar a janelinha encerra o painel.

Dados (banco, backups e configuração): %APPDATA%\ConnectFoodCentral
Gerar o .exe: scripts\gerar-central-exe.bat
"""
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

NOME = "ConnectFoodCentral"
PORTA_INICIAL = 9000


def pasta_dados() -> Path:
    p = Path(os.getenv("APPDATA") or Path.home()) / NOME
    p.mkdir(parents=True, exist_ok=True)
    return p


def preparar_ambiente(pasta: Path) -> dict:
    """Cria o .env na primeira vez (com senha aleatória) e carrega as variáveis para o ambiente."""
    arq = pasta / ".env"
    novo = not arq.exists()
    if novo:
        arq.write_text(
            "CENTRAL_USUARIO=admin\n"
            f"CENTRAL_SENHA={secrets.token_urlsafe(9)}\n"
            f"CENTRAL_SECRET={secrets.token_urlsafe(32)}\n"
            "CENTRAL_DOMINIO=seudominio.com.br\n", encoding="utf-8")
    valores = {}
    for linha in arq.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            k, v = linha.split("=", 1)
            valores[k.strip()] = v.strip().strip('"').strip("'")
    for chave, padrao in (("CENTRAL_SENHA", secrets.token_urlsafe(9)), ("CENTRAL_SECRET", secrets.token_urlsafe(32))):
        if not valores.get(chave):          # .env editado e sem a chave: completa e grava
            valores[chave] = padrao
            with arq.open("a", encoding="utf-8") as f:
                f.write(f"\n{chave}={padrao}\n")
    for k, v in valores.items():
        os.environ.setdefault(k, v)
    os.environ.setdefault("CENTRAL_DATA_DIR", str(pasta / "central_data"))
    return {"usuario": os.environ.get("CENTRAL_USUARIO", "admin"), "senha": os.environ["CENTRAL_SENHA"], "novo": novo}


def porta_livre(host: str, inicio: int = PORTA_INICIAL, fim: int = PORTA_INICIAL + 10):
    for p in range(inicio, fim + 1):
        with socket.socket() as s:
            try:
                s.bind((host, p))
                return p
            except OSError:
                continue
    return None


def central_ja_rodando(porta: int = PORTA_INICIAL) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/saude", timeout=1.5) as r:
            return r.read().decode().replace(" ", "") == '{"status":"ok"}'
    except Exception:
        return False


def esperar_no_ar(url: str, segundos: int = 15) -> bool:
    for _ in range(segundos * 4):
        try:
            urllib.request.urlopen(url + "/saude", timeout=1).close()
            return True
        except Exception:
            time.sleep(0.25)
    return False


def janela(url: str, cred: dict, pasta: Path, servidor) -> None:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title("ConnectFood Central")
    root.resizable(False, False)
    pad = {"padx": 18, "pady": 4}
    tk.Label(root, text="ConnectFood Central", font=("Segoe UI", 15, "bold")).pack(padx=18, pady=(14, 2))
    tk.Label(root, text=f"Rodando em {url}").pack(**pad)
    tk.Label(root, text=f"Usuário: {cred['usuario']}").pack(**pad)
    oculta = "••••••••"
    senha = tk.StringVar(value=oculta)
    linha = tk.Frame(root)
    linha.pack(**pad)
    tk.Label(linha, text="Senha: ").pack(side="left")
    tk.Label(linha, textvariable=senha, font=("Consolas", 11)).pack(side="left")

    def alternar():
        senha.set(cred["senha"] if senha.get() == oculta else oculta)

    def copiar():
        root.clipboard_clear()
        root.clipboard_append(cred["senha"])
        messagebox.showinfo("ConnectFood Central", "Senha copiada.")

    def encerrar():
        if messagebox.askyesno("ConnectFood Central",
                               "Encerrar o painel?\n\nOs backups automáticos das empresas só acontecem enquanto o programa estiver aberto."):
            servidor.should_exit = True
            root.destroy()

    botoes = tk.Frame(root)
    botoes.pack(padx=18, pady=(8, 14))
    for texto, cmd in (("Abrir painel", lambda: webbrowser.open(url)), ("Mostrar senha", alternar),
                       ("Copiar senha", copiar),
                       ("Pasta de dados", lambda: os.startfile(pasta) if hasattr(os, "startfile") else None),
                       ("Encerrar", encerrar)):
        tk.Button(botoes, text=texto, command=cmd, width=13).pack(side="left", padx=3)
    root.protocol("WM_DELETE_WINDOW", encerrar)
    if cred["novo"]:
        messagebox.showinfo("Primeiro uso", "Foi criada uma senha para o painel.\nClique em Mostrar senha, anote-a e guarde.\n\n"
                            f"Ela fica no arquivo .env em:\n{pasta}")
    webbrowser.open(url)
    root.mainloop()


def main() -> None:
    pasta = pasta_dados()
    cred = preparar_ambiente(pasta)
    host = os.getenv("CENTRAL_HOST", "127.0.0.1")
    if central_ja_rodando():
        webbrowser.open(f"http://127.0.0.1:{PORTA_INICIAL}")
        return
    porta = porta_livre(host)
    if porta is None:
        import tkinter as tk
        from tkinter import messagebox
        tk.Tk().withdraw()
        messagebox.showerror("ConnectFood Central", f"Nenhuma porta livre entre {PORTA_INICIAL} e {PORTA_INICIAL + 10}.")
        return
    import uvicorn
    import central   # só depois de preparar o ambiente (lê as variáveis ao ser importado)
    servidor = uvicorn.Server(uvicorn.Config(central.app, host=host, port=porta, log_config=None))
    threading.Thread(target=servidor.run, daemon=True).start()
    url = f"http://127.0.0.1:{porta}"
    esperar_no_ar(url)
    janela(url, cred, pasta, servidor)


if __name__ == "__main__":
    main()
