"""
ConnectFood Central – painel do fornecedor.

Gerencia as instâncias (uma por empresa): verifica se estão no ar, suspende/reativa,
reseta a senha do administrador, faz e guarda backups e gera as variáveis de implantação.

Variáveis de ambiente:
    CENTRAL_USUARIO   usuário do painel (padrão: admin)
    CENTRAL_SENHA     senha do painel (OBRIGATÓRIA em produção)
    CENTRAL_SECRET    chave para assinar o login do painel
    CENTRAL_DOMINIO   domínio base das empresas (ex.: connectfood.com.br)
    CENTRAL_DATA_DIR  pasta persistente para banco e backups (padrão: ./central_data)
"""
import asyncio
import hashlib
import hmac
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, create_engine, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

DATA_DIR = Path(os.getenv("CENTRAL_DATA_DIR", "./central_data")).resolve()
BACKUPS = DATA_DIR / "backups"
BACKUPS.mkdir(parents=True, exist_ok=True)
USUARIO = os.getenv("CENTRAL_USUARIO", "admin")
SENHA = os.getenv("CENTRAL_SENHA") or secrets.token_urlsafe(10)
if not os.getenv("CENTRAL_SENHA"):
    print(f"[AVISO] CENTRAL_SENHA não definida. Senha temporária desta execução: {SENHA}")
SECRET = os.getenv("CENTRAL_SECRET") or secrets.token_urlsafe(32)
DOMINIO = os.getenv("CENTRAL_DOMINIO", "")
MANTER_BACKUPS = 14
BASE_URL = os.getenv("CENTRAL_URL_PUBLICA", "").rstrip("/")      # endereço público deste painel (usado nas variáveis de implantação)
WEBHOOK = os.getenv("CENTRAL_ALERTA_WEBHOOK", "")                # opcional: recebe um aviso quando uma empresa cai ou volta
GATEWAY_URL = os.getenv("CENTRAL_GATEWAY_URL", "").rstrip("/")  # porta de entrada dos sistemas (ex.: https://connectfood.onrender.com)
GATEWAY_TOKEN = os.getenv("GATEWAY_TOKEN", "")                  # segredo compartilhado com o gateway (o mesmo nas duas pontas)

engine = create_engine(f"sqlite:///{(DATA_DIR / 'central.db').as_posix()}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def agora() -> datetime:
    return datetime.now(timezone.utc)


class EmpresaModel(Base):
    __tablename__ = "empresas"
    id = Column(Integer, primary_key=True)
    nome = Column(String, nullable=False)
    codigo = Column(String, unique=True, index=True, nullable=False)
    url = Column(String, nullable=False)
    suporte_token = Column(String, nullable=False)
    secret_key = Column(String, nullable=False)
    status = Column(String, default="ATIVA")          # ATIVA ou SUSPENSA
    contato = Column(String, nullable=True)
    valor_mensal = Column(Float, default=0.0)
    vencimento = Column(String, nullable=True)        # AAAA-MM-DD
    observacao = Column(String, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora)
    ultimo_backup = Column(DateTime(timezone=True), nullable=True)
    chave_acesso = Column(String, unique=True, index=True)   # a empresa usa esta chave para se apresentar ao Central
    agente_em = Column(DateTime(timezone=True), nullable=True)   # último sinal enviado pela própria empresa
    agente_ms = Column(Integer, nullable=True)               # ping medido pela empresa (empresa -> Central)
    visto_em = Column(DateTime(timezone=True), nullable=True)    # último momento em que ela estava no ar
    visto_versao = Column(String, nullable=True)
    visto_url = Column(String, nullable=True)
    estado = Column(String, default="AGUARDANDO")            # AGUARDANDO, ONLINE ou OFFLINE
    estado_desde = Column(DateTime(timezone=True), nullable=True)
    link_chave = Column(String, index=True)                  # chave aleatória do link /ir/<chave> (pública; NÃO é a chave de acesso)
    acessos = Column(Integer, default=0)                     # quantas vezes o link foi aberto
    ultimo_acesso = Column(DateTime(timezone=True), nullable=True)


class ChecagemModel(Base):
    __tablename__ = "checagens"
    id = Column(Integer, primary_key=True)
    empresa_id = Column(Integer, index=True, nullable=False)
    quando = Column(DateTime(timezone=True), index=True, default=agora)
    ok = Column(Boolean, default=False)
    ms = Column(Integer, nullable=True)
    origem = Column(String, default="central")


class EventoModel(Base):
    __tablename__ = "eventos"
    id = Column(Integer, primary_key=True)
    empresa_id = Column(Integer, nullable=True)
    quando = Column(DateTime(timezone=True), default=agora)
    tipo = Column(String)
    mensagem = Column(String)


class AdminModel(Base):
    __tablename__ = "admins"
    id = Column(Integer, primary_key=True)
    usuario = Column(String, unique=True, index=True, nullable=False)
    senha_hash = Column(String, nullable=False)
    criado_em = Column(DateTime(timezone=True), default=agora)


Base.metadata.create_all(bind=engine)


def nova_chave() -> str:
    return "cgk_" + secrets.token_urlsafe(24)


def nova_link_chave() -> str:
    """16 caracteres aleatórios (A-Z a-z 0-9 - _), sempre com ao menos uma maiúscula (o ConnectFood.exe usa isso para reconhecê-la)."""
    while True:
        k = secrets.token_urlsafe(12)
        if any(c.isupper() for c in k):
            return k


def utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def iso(dt):
    dt = utc(dt)
    return dt.isoformat() if dt else None


def hash_senha(senha: str, sal: Optional[str] = None) -> str:
    sal = sal or secrets.token_hex(8)
    return f"{sal}${hashlib.pbkdf2_hmac('sha256', senha.encode(), sal.encode(), 200_000).hex()}"


def confere_senha(senha: str, guardado: str) -> bool:
    sal = guardado.split("$")[0]
    return hmac.compare_digest(hash_senha(senha, sal), guardado)


def migrar() -> None:
    """Bancos criados em versões anteriores ganham as colunas novas sozinhos."""
    novas = {"chave_acesso": "VARCHAR", "agente_em": "DATETIME", "agente_ms": "INTEGER", "visto_em": "DATETIME",
             "visto_versao": "VARCHAR", "visto_url": "VARCHAR", "estado": "VARCHAR", "estado_desde": "DATETIME",
             "link_chave": "VARCHAR", "acessos": "INTEGER", "ultimo_acesso": "DATETIME"}
    with engine.begin() as c:
        tem = {r[1] for r in c.execute(text("PRAGMA table_info(empresas)"))}
        for nome, tipo in novas.items():
            if nome not in tem:
                c.execute(text(f"ALTER TABLE empresas ADD COLUMN {nome} {tipo}"))
    db = SessionLocal()
    try:
        for e in db.query(EmpresaModel).filter(EmpresaModel.chave_acesso.is_(None)).all():
            e.chave_acesso = nova_chave()
        for e in db.query(EmpresaModel).filter(EmpresaModel.link_chave.is_(None)).all():
            e.link_chave = nova_link_chave()
        if db.query(AdminModel).count() == 0:     # primeiro administrador = usuário e senha das variáveis de ambiente
            db.add(AdminModel(usuario=USUARIO.strip().lower(), senha_hash=hash_senha(SENHA)))
        db.commit()
    finally:
        db.close()


class LoginIn(BaseModel):
    usuario: str
    senha: str


class AdminIn(BaseModel):
    usuario: str = Field(pattern=r"^[a-z0-9._-]{3,30}$")
    senha: str = Field(min_length=8, max_length=128)


class TrocaSenhaIn(BaseModel):
    atual: str
    nova: str = Field(min_length=8, max_length=128)


class AgenteIn(BaseModel):
    versao: Optional[str] = Field(None, max_length=20)
    empresa: Optional[str] = Field(None, max_length=120)
    url: Optional[str] = Field(None, max_length=200)
    ping_ms: Optional[int] = Field(None, ge=0, le=600000)


class EmpresaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    codigo: str = Field(pattern=r"^[a-z0-9-]{3,30}$")
    url: Optional[str] = Field(None, max_length=200)
    contato: Optional[str] = Field(None, max_length=200)
    valor_mensal: float = Field(0, ge=0)
    vencimento: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    observacao: Optional[str] = Field(None, max_length=500)


class SuspensaoIn(BaseModel):
    suspenso: bool


class ResetIn(BaseModel):
    usuario: Optional[str] = None
    nova_senha: Optional[str] = Field(None, min_length=6, max_length=128)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


bearer = HTTPBearer(auto_error=False)


def autenticar(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer), db: Session = Depends(get_db)) -> str:
    try:
        sub = jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])["sub"]
    except Exception:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    if not db.query(AdminModel).filter(AdminModel.usuario == sub).first():
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    return sub


def pub(e: EmpresaModel) -> dict:
    return {"id": e.id, "nome": e.nome, "codigo": e.codigo, "url": e.url, "status": e.status,
            "contato": e.contato, "valor_mensal": e.valor_mensal, "vencimento": e.vencimento,
            "observacao": e.observacao, "ultimo_backup": e.ultimo_backup.isoformat() if e.ultimo_backup else None}


def base_url(req: Request) -> str:
    return BASE_URL or str(req.base_url).rstrip("/")


def implantacao(e: EmpresaModel, base: str = "") -> str:
    return (f"EMPRESA_NOME={e.nome}\nSECRET_KEY={e.secret_key}\nSUPORTE_TOKEN={e.suporte_token}\nDATA_DIR=/data\n"
            f"CENTRAL_URL={base}\nCHAVE_ACESSO={e.chave_acesso}\nURL_PUBLICA={e.url}\n\n"
            f"# CENTRAL_URL + CHAVE_ACESSO fazem a empresa se apresentar ao Central (status, ping e link), mesmo em rede interna.\n"
            f"# Endereço do sistema: {e.url}\n# Monte um disco persistente em /data (é lá que fica o banco desta empresa).")


async def chamar(e: EmpresaModel, metodo: str, caminho: str, json=None, timeout: float = 20):
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.request(metodo, e.url + caminho, json=json, headers={"X-Suporte-Token": e.suporte_token})
    except httpx.HTTPError as ex:
        raise HTTPException(status_code=502, detail=f"Sem comunicação com {e.nome} ({type(ex).__name__}).")
    if r.status_code == 404:
        raise HTTPException(status_code=502, detail="A instância não tem SUPORTE_TOKEN configurado ou não é a versão 3.0.")
    if r.status_code >= 400:
        try:
            det = r.json().get("detail")
        except Exception:
            det = r.text[:200]
        raise HTTPException(status_code=502, detail=f"A empresa respondeu {r.status_code}: {det}")
    return r


async def checar(e: EmpresaModel) -> dict:
    t = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(e.url + "/saude")
        r.raise_for_status()
        d = r.json()
        return {"id": e.id, "online": True, "ms": int((time.perf_counter() - t) * 1000),
                "versao": d.get("versao"), "suspenso": d.get("suspenso")}
    except Exception as ex:
        return {"id": e.id, "online": False, "erro": type(ex).__name__}


async def fazer_backup(e: EmpresaModel, db: Session) -> str:
    r = await chamar(e, "GET", "/api/v1/suporte/backup", timeout=120)
    pasta = BACKUPS / e.codigo
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / f"{agora():%Y%m%d-%H%M%S}.db"
    arq.write_bytes(r.content)
    for velho in sorted(pasta.glob("*.db"))[:-MANTER_BACKUPS]:
        velho.unlink()
    e.ultimo_backup = agora()
    db.commit()
    return arq.name


async def agendador():
    """Backup automático: a cada 10 min confere quem está há mais de 24 h sem cópia."""
    await asyncio.sleep(60)
    while True:
        db = SessionLocal()
        try:
            for e in db.query(EmpresaModel).filter(EmpresaModel.status == "ATIVA").all():
                if not e.ultimo_backup or agora() - e.ultimo_backup.replace(tzinfo=timezone.utc) > timedelta(hours=24):
                    try:
                        await fazer_backup(e, db)
                    except Exception as ex:
                        print(f"[AVISO] Backup automático falhou para {e.codigo}: {ex}")
        finally:
            db.close()
        await asyncio.sleep(600)


def registrar(db: Session, e: Optional[EmpresaModel], tipo: str, msg: str) -> None:
    db.add(EventoModel(empresa_id=e.id if e else None, quando=agora(), tipo=tipo, mensagem=msg))


async def alertar(msg: str) -> None:
    if not WEBHOOK:
        return
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            await c.post(WEBHOOK, json={"content": msg, "text": msg})
    except Exception as ex:
        print(f"[AVISO] Não foi possível enviar o alerta: {ex}")


async def mudar_estado(e: EmpresaModel, novo: str, db: Session) -> None:
    antes = e.estado or "AGUARDANDO"
    e.estado, e.estado_desde = novo, agora()
    if novo == "OFFLINE":
        msg = f"{e.nome} ficou OFFLINE."
    elif antes == "OFFLINE":
        msg = f"{e.nome} voltou ao ar."
    else:
        return
    registrar(db, e, "ESTADO", msg)
    await alertar(msg)


async def aplicar(e: EmpresaModel, r: dict, db: Session) -> dict:
    """Registra uma checagem. OFFLINE só depois de 2 falhas seguidas, para não alarmar por um tropeço."""
    agora_ = agora()
    ag = utc(e.agente_em)
    agente_ok = bool(ag and agora_ - ag < timedelta(seconds=150))
    ok = r["online"] or agente_ok
    db.add(ChecagemModel(empresa_id=e.id, quando=agora_, ok=ok, ms=r.get("ms") if r["online"] else None,
                         origem="central" if r["online"] or not agente_ok else "agente"))
    db.flush()
    if ok:
        e.visto_em = agora_
        if r["online"] and r.get("versao"):
            e.visto_versao = r["versao"]
    ultimas = db.query(ChecagemModel.ok).filter(ChecagemModel.empresa_id == e.id).order_by(ChecagemModel.id.desc()).limit(2).all()
    atual = e.estado or "AGUARDANDO"
    novo = "ONLINE" if ok else ("OFFLINE" if len(ultimas) == 2 and not any(u[0] for u in ultimas) else atual)
    if novo != atual:
        await mudar_estado(e, novo, db)
    db.commit()
    return r


async def monitor():
    """A cada minuto: ping em todas as empresas, histórico e alertas."""
    await asyncio.sleep(20)
    while True:
        db = SessionLocal()
        try:
            empresas = db.query(EmpresaModel).all()
            resultados = await asyncio.gather(*(checar(e) for e in empresas))
            for e, r in zip(empresas, resultados):
                try:
                    await aplicar(e, r, db)
                except Exception as ex:
                    print(f"[AVISO] Monitoramento falhou para {e.codigo}: {ex}")
            db.query(ChecagemModel).filter(ChecagemModel.quando < agora() - timedelta(days=7)).delete()
            db.commit()
        finally:
            db.close()
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(_):
    migrar()
    tarefas = [asyncio.create_task(agendador()), asyncio.create_task(monitor())]
    yield
    for t in tarefas:
        t.cancel()


app = FastAPI(title="ConnectFood Central", lifespan=lifespan, docs_url=None, redoc_url=None)


def buscar(db: Session, empresa_id: int) -> EmpresaModel:
    e = db.get(EmpresaModel, empresa_id)
    if not e:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return e


@app.get("/")
def pagina():
    return FileResponse(Path(__file__).with_name("central.html"))


@app.get("/saude", include_in_schema=False)
def saude():
    return {"status": "ok"}


FALHAS: dict = {}


@app.post("/api/login")
async def login(d: LoginIn, req: Request, db: Session = Depends(get_db)):
    chave = f"{req.client.host if req.client else '?'}|{d.usuario.strip().lower()}"
    n, ate = FALHAS.get(chave, (0, 0.0))
    if ate > time.time():
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 5 minutos.")
    a = db.query(AdminModel).filter(AdminModel.usuario == d.usuario.strip().lower()).first()
    if not (a and confere_senha(d.senha, a.senha_hash)):
        n += 1
        FALHAS[chave] = (n, time.time() + 300 if n >= 5 else 0.0)
        await asyncio.sleep(1)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    FALHAS.pop(chave, None)
    return {"token": jwt.encode({"sub": a.usuario, "exp": agora() + timedelta(hours=12)}, SECRET, algorithm="HS256"), "usuario": a.usuario}


@app.get("/api/empresas")
def listar(_: None = Depends(autenticar), db: Session = Depends(get_db)):
    return [pub(e) for e in db.query(EmpresaModel).order_by(EmpresaModel.nome).all()]


@app.post("/api/empresas", status_code=201)
def criar(d: EmpresaIn, req: Request, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    if db.query(EmpresaModel).filter(EmpresaModel.codigo == d.codigo).first():
        raise HTTPException(status_code=400, detail="Já existe uma empresa com este código.")
    e = EmpresaModel(nome=d.nome, codigo=d.codigo, url=(d.url or (f"https://{d.codigo}.{DOMINIO}" if DOMINIO else f"https://connectfood-{d.codigo}.onrender.com")).rstrip("/"),
                     suporte_token=secrets.token_urlsafe(32), secret_key=secrets.token_urlsafe(32), chave_acesso=nova_chave(), link_chave=nova_link_chave(), acessos=0, estado="AGUARDANDO",
                     contato=d.contato, valor_mensal=d.valor_mensal, vencimento=d.vencimento, observacao=d.observacao)
    db.add(e)
    db.commit()
    db.refresh(e)
    registrar(db, e, "EMPRESA", f"{e.nome} cadastrada.")
    db.commit()
    return {**pub(e), "implantacao": implantacao(e, base_url(req))}


@app.put("/api/empresas/{empresa_id}")
def editar(empresa_id: int, d: EmpresaIn, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    e.nome, e.contato, e.valor_mensal, e.vencimento, e.observacao = d.nome, d.contato, d.valor_mensal, d.vencimento, d.observacao
    if d.url:
        e.url = d.url.rstrip("/")
    db.commit()
    return pub(e)


@app.delete("/api/empresas/{empresa_id}")
def excluir(empresa_id: int, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    db.delete(buscar(db, empresa_id))   # remove só o cadastro no painel; a instância e os backups continuam
    db.commit()
    return {"mensagem": "Empresa removida do painel."}


@app.get("/api/empresas/{empresa_id}/implantacao")
def ver_implantacao(empresa_id: int, req: Request, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    return {"texto": implantacao(e, base_url(req)), "chave": e.chave_acesso, "link": f"/ir/{e.codigo}", "link_privado": f"/ir/{e.link_chave}"}


@app.post("/api/verificar")
async def verificar(_: str = Depends(autenticar), db: Session = Depends(get_db)):
    empresas = db.query(EmpresaModel).all()
    for e, r in zip(empresas, await asyncio.gather(*(checar(e) for e in empresas))):
        await aplicar(e, r, db)
    return montar_painel(db)


@app.get("/api/empresas/{empresa_id}/resumo")
async def resumo(empresa_id: int, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    return (await chamar(buscar(db, empresa_id), "GET", "/api/v1/suporte/resumo")).json()


@app.post("/api/empresas/{empresa_id}/suspender")
async def suspender(empresa_id: int, d: SuspensaoIn, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    await chamar(e, "POST", "/api/v1/suporte/suspender", {"suspenso": d.suspenso})
    e.status = "SUSPENSA" if d.suspenso else "ATIVA"
    registrar(db, e, "SUSPENSAO", f"{e.nome} {'suspensa' if d.suspenso else 'reativada'}.")
    db.commit()
    return pub(e)


@app.post("/api/empresas/{empresa_id}/resetar-admin")
async def resetar_admin(empresa_id: int, d: ResetIn, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    senha = d.nova_senha or secrets.token_urlsafe(9)
    r = await chamar(buscar(db, empresa_id), "POST", "/api/v1/suporte/resetar-admin",
                     {"usuario": d.usuario or None, "nova_senha": senha})
    e = buscar(db, empresa_id)
    registrar(db, e, "SENHA", f"Senha do administrador de {e.nome} redefinida.")
    db.commit()
    return {"usuario": r.json()["usuario"], "senha": senha}


@app.post("/api/empresas/{empresa_id}/backup")
async def backup_agora(empresa_id: int, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    return {"arquivo": await fazer_backup(buscar(db, empresa_id), db)}


@app.get("/api/empresas/{empresa_id}/backups")
def listar_backups(empresa_id: int, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    pasta = BACKUPS / buscar(db, empresa_id).codigo
    return [{"nome": a.name, "mb": round(a.stat().st_size / 1_048_576, 2)}
            for a in sorted(pasta.glob("*.db"), reverse=True)] if pasta.exists() else []


@app.get("/api/empresas/{empresa_id}/backups/{arquivo}")
def baixar_backup(empresa_id: int, arquivo: str, _: None = Depends(autenticar), db: Session = Depends(get_db)):
    if not re.fullmatch(r"\d{8}-\d{6}\.db", arquivo):
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido.")
    caminho = BACKUPS / buscar(db, empresa_id).codigo / arquivo
    if not caminho.exists():
        raise HTTPException(status_code=404, detail="Backup não encontrado.")
    return FileResponse(caminho, filename=f"{buscar(db, empresa_id).codigo}-{arquivo}")


# ======================= Monitoramento por chave de acesso, painel, link e administradores =======================

@app.post("/api/agente/ping")
def agente_ping(d: AgenteIn, x_chave_acesso: str = Header(""), db: Session = Depends(get_db)):
    """Chamado pelo servidor da empresa (a cada minuto) com a chave de acesso. Funciona também em rede interna."""
    e = db.query(EmpresaModel).filter(EmpresaModel.chave_acesso == x_chave_acesso).first() if x_chave_acesso else None
    if not e:
        raise HTTPException(status_code=401, detail="Chave de acesso inválida.")
    e.agente_em = e.visto_em = agora()
    e.agente_ms = d.ping_ms
    if d.versao:
        e.visto_versao = d.versao
    if d.url:
        e.visto_url = d.url.rstrip("/")
    if e.estado != "ONLINE":
        e.estado, e.estado_desde = "ONLINE", agora()
        registrar(db, e, "ESTADO", f"{e.nome} está no ar.")
    db.commit()
    return {"ok": True, "status": e.status, "hora": agora().isoformat()}


@app.get("/ir/{ident}", include_in_schema=False)
def ir(ident: str, db: Session = Depends(get_db)):
    """Direcionamento: /ir/<código da empresa> (legível) ou /ir/<chave aleatória> (privado). Os dois levam ao sistema da empresa."""
    e = None
    if 3 <= len(ident) <= 64:
        e = (db.query(EmpresaModel).filter(EmpresaModel.link_chave == ident).first()
             or db.query(EmpresaModel).filter(EmpresaModel.codigo == ident.strip().lower()).first())
    if not e:
        return HTMLResponse("<h2>Empresa não encontrada.</h2><p>Confira o link ou peça um novo ao fornecedor.</p>", status_code=404)
    if e.status == "SUSPENSA":
        return HTMLResponse("<h2>Acesso suspenso.</h2><p>Entre em contato com o fornecedor.</p>", status_code=403)
    destino = e.url or e.visto_url
    if not destino:
        return HTMLResponse("<h2>Endereço não configurado.</h2><p>Cadastre o endereço do sistema desta empresa no Central.</p>", status_code=404)
    e.acessos = (e.acessos or 0) + 1
    e.ultimo_acesso = agora()
    db.commit()
    return RedirectResponse(destino, status_code=307)


def item_painel(e: EmpresaModel, db: Session) -> dict:
    linhas = db.query(ChecagemModel.ok, ChecagemModel.ms).filter(
        ChecagemModel.empresa_id == e.id, ChecagemModel.quando >= agora() - timedelta(hours=24)).order_by(ChecagemModel.id).all()
    uptime = round(100 * sum(1 for o, _ in linhas if o) / len(linhas), 1) if linhas else None
    ms = [m for o, m in linhas if o and m]
    ag = utc(e.agente_em)
    dias = None
    if e.vencimento:
        try:
            dias = (date.fromisoformat(e.vencimento) - date.today()).days
        except ValueError:
            pass
    return {"id": e.id, "nome": e.nome, "codigo": e.codigo, "url": e.url, "link": (f"{GATEWAY_URL}/ir/{e.codigo}" if GATEWAY_URL else f"/ir/{e.codigo}"), "link_privado": f"/ir/{e.link_chave}", "acessos": e.acessos or 0, "ultimo_acesso": iso(e.ultimo_acesso), "status": e.status,
            "estado": e.estado or "AGUARDANDO", "estado_desde": iso(e.estado_desde), "visto_em": iso(e.visto_em),
            "ping_ms": ms[-1] if ms else None, "ping_medio": round(sum(ms[-30:]) / len(ms[-30:])) if ms else None,
            "ping_agente_ms": e.agente_ms if ag and agora() - ag < timedelta(seconds=150) else None,
            "uptime24": uptime, "versao": e.visto_versao, "serie": [{"ok": bool(o), "ms": m} for o, m in linhas[-40:]],
            "vencimento": e.vencimento, "dias_vencimento": dias, "valor_mensal": e.valor_mensal, "contato": e.contato,
            "observacao": e.observacao, "ultimo_backup": iso(e.ultimo_backup)}


def montar_painel(db: Session) -> dict:
    itens = [item_painel(e, db) for e in db.query(EmpresaModel).order_by(EmpresaModel.nome).all()]
    pings = [i["ping_medio"] for i in itens if i["ping_medio"]]
    return {"empresas": itens, "resumo": {
        "total": len(itens), "online": sum(1 for i in itens if i["estado"] == "ONLINE" and i["status"] != "SUSPENSA"),
        "offline": sum(1 for i in itens if i["estado"] == "OFFLINE"), "suspensas": sum(1 for i in itens if i["status"] == "SUSPENSA"),
        "vencidas": sum(1 for i in itens if i["dias_vencimento"] is not None and i["dias_vencimento"] < 0),
        "receita": round(sum(i["valor_mensal"] or 0 for i in itens if i["status"] != "SUSPENSA"), 2),
        "ping_medio": round(sum(pings) / len(pings)) if pings else None}}


@app.get("/api/painel")
def painel(_: str = Depends(autenticar), db: Session = Depends(get_db)):
    return montar_painel(db)


@app.post("/api/empresas/{empresa_id}/verificar")
async def verificar_uma(empresa_id: int, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    await aplicar(e, await checar(e), db)
    return item_painel(e, db)


@app.post("/api/empresas/{empresa_id}/chave")
def nova_chave_empresa(empresa_id: int, req: Request, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    e.chave_acesso = nova_chave()
    registrar(db, e, "CHAVE", f"Nova chave de acesso gerada para {e.nome}.")
    db.commit()
    return {"chave": e.chave_acesso, "texto": implantacao(e, base_url(req))}


@app.get("/api/gateway/empresa/{codigo}", include_in_schema=False)
def gateway_empresa(codigo: str, x_gateway_token: str = Header(""), db: Session = Depends(get_db)):
    """Consulta do gateway: onde está o sistema desta empresa e se ela está liberada."""
    if not GATEWAY_TOKEN or not hmac.compare_digest(x_gateway_token.encode(), GATEWAY_TOKEN.encode()):
        raise HTTPException(status_code=401, detail="Token do gateway inválido.")
    e = db.query(EmpresaModel).filter(EmpresaModel.codigo == codigo.strip().lower()).first()
    if not e:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    e.acessos = (e.acessos or 0) + 1
    e.ultimo_acesso = agora()
    db.commit()
    return {"url": e.url or e.visto_url or "", "status": e.status, "nome": e.nome}


@app.post("/api/empresas/{empresa_id}/link")
def novo_link(empresa_id: int, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    e = buscar(db, empresa_id)
    e.link_chave = nova_link_chave()
    registrar(db, e, "LINK", f"Novo link de acesso gerado para {e.nome}.")
    db.commit()
    return {"link_privado": f"/ir/{e.link_chave}"}


@app.get("/api/eventos")
def eventos(limite: int = 100, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    nomes = {e.id: e.nome for e in db.query(EmpresaModel).all()}
    linhas = db.query(EventoModel).order_by(EventoModel.id.desc()).limit(max(1, min(limite, 500))).all()
    return [{"quando": iso(x.quando), "tipo": x.tipo, "empresa": nomes.get(x.empresa_id, "–"), "mensagem": x.mensagem} for x in linhas]


@app.get("/api/me")
def eu(usuario: str = Depends(autenticar)):
    return {"usuario": usuario}


@app.get("/api/admins")
def listar_admins(_: str = Depends(autenticar), db: Session = Depends(get_db)):
    return [{"id": a.id, "usuario": a.usuario, "criado_em": iso(a.criado_em)} for a in db.query(AdminModel).order_by(AdminModel.usuario).all()]


@app.post("/api/admins", status_code=201)
def criar_admin(d: AdminIn, _: str = Depends(autenticar), db: Session = Depends(get_db)):
    if db.query(AdminModel).filter(AdminModel.usuario == d.usuario).first():
        raise HTTPException(status_code=400, detail="Já existe um administrador com este usuário.")
    db.add(AdminModel(usuario=d.usuario, senha_hash=hash_senha(d.senha)))
    registrar(db, None, "ADMIN", f"Administrador {d.usuario} criado.")
    db.commit()
    return {"mensagem": "Administrador criado."}


@app.delete("/api/admins/{admin_id}")
def remover_admin(admin_id: int, eu_: str = Depends(autenticar), db: Session = Depends(get_db)):
    a = db.get(AdminModel, admin_id)
    if not a:
        raise HTTPException(status_code=404, detail="Administrador não encontrado.")
    if a.usuario == eu_:
        raise HTTPException(status_code=400, detail="Você não pode remover o próprio acesso.")
    db.delete(a)
    registrar(db, None, "ADMIN", f"Administrador {a.usuario} removido.")
    db.commit()
    return {"mensagem": "Administrador removido."}


@app.post("/api/admins/senha")
def trocar_senha(d: TrocaSenhaIn, eu_: str = Depends(autenticar), db: Session = Depends(get_db)):
    a = db.query(AdminModel).filter(AdminModel.usuario == eu_).first()
    if not confere_senha(d.atual, a.senha_hash):
        raise HTTPException(status_code=400, detail="A senha atual não confere.")
    a.senha_hash = hash_senha(d.nova)
    db.commit()
    return {"mensagem": "Senha alterada."}
