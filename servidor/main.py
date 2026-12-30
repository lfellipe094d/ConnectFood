"""
ConnectFood – gestão e PDV para restaurantes (v3.2)

Dependências:
    pip install fastapi uvicorn sqlalchemy \
                pydantic pyjwt python-multipart

Variáveis de ambiente:
    SECRET_KEY  -> chave para assinar os tokens JWT (obrigatória em produção)
"""
import csv
import hashlib
import hmac
import html
import io
import json
import os
import random
import re
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unicodedata
from urllib.parse import quote
import uuid
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import jwt
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from starlette.background import BackgroundTask
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    Boolean, Column, DateTime, Enum as SQLEnum, Float, ForeignKey, Integer, String,
    create_engine, event, inspect, text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

# ==========================================
# CONFIGURAÇÕES
# ==========================================
def _carregar_env() -> None:
    """Lê um arquivo .env (ao lado do .exe, na pasta atual ou do main.py). Variáveis do sistema têm prioridade."""
    pastas = [Path.cwd(), Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        pastas.insert(0, Path(sys.executable).resolve().parent)
    for pasta in pastas:
        arq = pasta / ".env"
        if arq.is_file():
            for linha in arq.read_text(encoding="utf-8").splitlines():
                linha = linha.strip()
                if linha and not linha.startswith("#") and "=" in linha:
                    k, v = linha.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break


_carregar_env()
VERSAO = "3.3"
EMPRESA_NOME = os.getenv("EMPRESA_NOME", "")

# --- Chave de acesso do Central: a empresa se apresenta (status, ping e link) a cada minuto. Opcional. ---
CENTRAL_URL = os.getenv("CENTRAL_URL", "").rstrip("/")
CHAVE_ACESSO = os.getenv("CHAVE_ACESSO", "")
URL_PUBLICA = os.getenv("URL_PUBLICA", "").rstrip("/")


def _agente_central() -> None:
    import json
    import time
    import urllib.request

    ping = None
    while True:
        try:
            t0 = time.perf_counter()
            corpo = json.dumps({"versao": VERSAO, "empresa": EMPRESA_NOME, "url": URL_PUBLICA or None, "ping_ms": ping}).encode()
            req = urllib.request.Request(CENTRAL_URL + "/api/agente/ping", data=corpo, method="POST",
                                         headers={"Content-Type": "application/json", "X-Chave-Acesso": CHAVE_ACESSO})
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
            ping = int((time.perf_counter() - t0) * 1000)
        except Exception:
            ping = None
        time.sleep(60)


if CENTRAL_URL and CHAVE_ACESSO:
    import threading

    threading.Thread(target=_agente_central, daemon=True).start()
# Como .exe: dados ficam na pasta "dados" ao lado do programa. Em servidor: DATA_DIR (disco persistente).
DATA_DIR = Path(os.getenv("DATA_DIR") or (Path(sys.executable).resolve().parent / "dados"
                                          if getattr(sys, "frozen", False) else ".")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "sistema_vidracaria.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"
def _chave_secreta() -> str:
    """SECRET_KEY do ambiente; senão uma chave gerada uma vez e guardada em DATA_DIR (logins sobrevivem a reinícios)."""
    env = os.getenv("SECRET_KEY")
    if env:
        return env
    arq = DATA_DIR / ".secret_key"
    try:
        if arq.exists():
            return arq.read_text(encoding="utf-8").strip()
        chave = secrets.token_urlsafe(48)
        arq.write_text(chave, encoding="utf-8")
        return chave
    except OSError:
        return secrets.token_urlsafe(32)


SECRET_KEY = _chave_secreta()
ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60 * 8
VELOCIDADE_LIMITE_KMH = 80.0

engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
@event.listens_for(engine, "connect")
def _pragmas_sqlite(conexao, _):
    cur = conexao.cursor()
    cur.execute("PRAGMA journal_mode=WAL")   # leituras e escritas simultâneas sem travar
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

PBKDF2_ITERACOES = 390_000
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
oauth2_opcional = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _utc(dt):
    """Datas lidas do SQLite vêm sem fuso: tratamos como UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def hash_password(password: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), sal, PBKDF2_ITERACOES)
    return f"pbkdf2_sha256${PBKDF2_ITERACOES}${sal.hex()}${h.hex()}"


def verify_password(plain: str, hashed: str) -> bool:
    try:
        _, iteracoes, sal, esperado = hashed.split("$")
        h = hashlib.pbkdf2_hmac("sha256", plain.encode(), bytes.fromhex(sal), int(iteracoes))
        return hmac.compare_digest(h.hex(), esperado)
    except (ValueError, TypeError):
        return False


# ==========================================
# ENUMS
# ==========================================
class UserRole(str, Enum):
    ADMIN = "ADMIN"
    VENDEDOR = "VENDEDOR"
    ESTOQUE = "ESTOQUE"
    MOTORISTA = "MOTORISTA"
    GARCOM = "GARCOM"           # lança pedidos de mesa e envia à cozinha; não recebe pagamento
    CAIXA = "CAIXA"             # PDV de balcão, caixa e recebimentos
    FINANCEIRO = "FINANCEIRO"   # caixa, contas a receber e relatórios de todas as vendas


class OrderStatus(str, Enum):
    ORCAMENTO = "ORCAMENTO"
    PENDENTE_SEPARACAO = "PENDENTE_SEPARACAO"
    EM_SEPARACAO = "EM_SEPARACAO"
    SEPARADO_E_ETIQUETADO = "SEPARADO_E_ETIQUETADO"
    EM_ROTA = "EM_ROTA"
    CONCLUIDO = "CONCLUIDO"


class StatusComputadorBordo(str, Enum):
    OCIOSO = "OCIOSO"
    ROTA_ATIVA = "ROTA_ATIVA"
    EM_ENTREGA = "EM_ENTREGA"
    CONCLUIDO = "CONCLUIDO"


# ==========================================
# MODELOS ORM
# ==========================================
class UserModel(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False)
    usuario = Column(String, unique=True, index=True, nullable=False)
    senha_hash = Column(String, nullable=False)
    role = Column(SQLEnum(UserRole), default=UserRole.VENDEDOR, nullable=False)
    ativo = Column(Boolean, default=True)
    trocar_senha = Column(Boolean, default=False)


class ProductModel(Base):
    __tablename__ = "produtos"
    id = Column(Integer, primary_key=True, index=True)
    codigo_barras = Column(String, unique=True, index=True, nullable=False)
    nome = Column(String, nullable=False)
    tipo = Column(String, default="PRATO")      # PRATO, LANCHE, BEBIDA, SOBREMESA, INGREDIENTE, COMBO, SERVICO, OUTRO
    unidade = Column(String, default="UN")      # UN, M2 (corte por área), ML (metro linear), KG
    silhueta = Column(String, nullable=True)    # máscara 48x48 do perfil (576 caracteres hexadecimais)
    espessura_mm = Column(Float, nullable=True)
    cor = Column(String, nullable=True)
    quantidade_atual = Column(Float, default=0.0, nullable=False)
    quantidade_reservada = Column(Float, default=0.0, nullable=False)
    estoque_minimo = Column(Float, default=0.0)
    preco_custo = Column(Float, default=0.0)
    preco_unitario = Column(Float, default=0.0, nullable=False)


class CustomerModel(Base):
    __tablename__ = "clientes"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, nullable=False, index=True)
    documento = Column(String, nullable=True)
    telefone = Column(String, nullable=True)
    endereco = Column(String, nullable=True)
    bairro = Column(String, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora)


class RotaModel(Base):
    """Rota de entrega definida pelo administrador: agrupa bairros e pode ter um motorista padrão."""
    __tablename__ = "rotas"
    id = Column(Integer, primary_key=True)
    nome = Column(String, unique=True, nullable=False)
    bairros = Column(String, nullable=False, default="")        # um bairro por linha
    motorista_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    ativa = Column(Boolean, default=True)
    taxa = Column(Float, default=0.0)                           # taxa de entrega da zona (R$)


class OrderModel(Base):
    __tablename__ = "pedidos"
    id = Column(Integer, primary_key=True, index=True)
    codigo_pedido = Column(String, unique=True, index=True, nullable=False)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=True)
    cliente_nome = Column(String, nullable=False)
    tipo_entrega = Column(String, default="ENTREGA")   # ENTREGA (por rota), RETIRADA (balcão) ou TRANSPORTADORA
    endereco_entrega = Column(String, nullable=False, default="")
    rota_bairro = Column(String, nullable=False, default="")   # nome da rota no momento da venda
    rota_id = Column(Integer, nullable=True, index=True)
    transportadora = Column(String, nullable=True)
    rastreio = Column(String, nullable=True)                    # código de rastreio / conhecimento de transporte
    vendedor_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    motorista_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    status = Column(SQLEnum(OrderStatus), default=OrderStatus.PENDENTE_SEPARACAO, nullable=False, index=True)
    desconto = Column(Float, default=0.0)
    total = Column(Float, default=0.0)
    forma_pagamento = Column(String, nullable=True)
    valor_recebido = Column(Float, nullable=True)
    pago = Column(Boolean, default=False)
    observacao = Column(String, nullable=True)
    vencimento = Column(String, nullable=True)            # AAAA-MM-DD (vendas a prazo)
    taxa_entrega = Column(Float, default=0.0)             # taxa da zona, já somada ao total
    latitude_entrega = Column(Float, nullable=True)       # alfinete no mapa do delivery
    longitude_entrega = Column(Float, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora, nullable=False)

    itens = relationship("OrderItemModel", back_populates="pedido", cascade="all, delete-orphan")
    pagamentos = relationship("PagamentoModel", cascade="all, delete-orphan")

    @property
    def valor_pago(self) -> float:
        return round(sum(p.valor or 0.0 for p in self.pagamentos), 2)


class OrderItemModel(Base):
    __tablename__ = "itens_pedido"
    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), nullable=False)
    produto_id = Column(Integer, ForeignKey("produtos.id"), nullable=False)
    quantidade = Column(Integer, nullable=False)          # nº de peças
    largura_mm = Column(Float, nullable=True)
    altura_mm = Column(Float, nullable=True)
    consumo = Column(Float, nullable=True)                # m², m ou un baixados do estoque
    preco_unitario = Column(Float, nullable=True)
    subtotal = Column(Float, nullable=True)
    custo_unitario = Column(Float, nullable=True)         # custo na data da venda (margem)

    pedido = relationship("OrderModel", back_populates="itens")
    produto = relationship("ProductModel")


class ConfigModel(Base):
    __tablename__ = "configuracoes"
    chave = Column(String, primary_key=True)
    valor = Column(String, nullable=True)


class ComputadorBordoModel(Base):
    __tablename__ = "computadores_bordo"
    id = Column(Integer, primary_key=True, index=True)
    motorista_id = Column(Integer, ForeignKey("usuarios.id"), unique=True, nullable=False)
    status_atual = Column(SQLEnum(StatusComputadorBordo), default=StatusComputadorBordo.OCIOSO)
    pedido_ativo_id = Column(Integer, ForeignKey("pedidos.id"), nullable=True)
    ultima_latitude = Column(Float, nullable=True)
    ultima_longitude = Column(Float, nullable=True)
    velocidade_atual = Column(Float, default=0.0)
    velocidade_maxima_jornada = Column(Float, default=0.0)
    atualizado_em = Column(DateTime(timezone=True), default=agora)
    bateria = Column(Float, nullable=True)
    precisao = Column(Float, nullable=True)
    rumo = Column(Float, nullable=True)


class TelemetriaModel(Base):
    """Histórico de posições dos caminhões (trilha no mapa). Mantém 30 dias."""
    __tablename__ = "telemetria"
    id = Column(Integer, primary_key=True)
    motorista_id = Column(Integer, ForeignKey("usuarios.id"), index=True, nullable=False)
    pedido_id = Column(Integer, nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    velocidade = Column(Float, default=0.0)
    precisao = Column(Float, nullable=True)
    rumo = Column(Float, nullable=True)
    bateria = Column(Float, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora, index=True)


class PagamentoModel(Base):
    """Recebimentos de pedidos. Base do caixa e dos relatórios."""
    __tablename__ = "pagamentos"
    id = Column(Integer, primary_key=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), index=True, nullable=False)
    valor = Column(Float, nullable=False)
    forma = Column(String, nullable=False)
    usuario_id = Column(Integer, nullable=True, index=True)
    criado_em = Column(DateTime(timezone=True), default=agora, index=True)


class CaixaModel(Base):
    __tablename__ = "caixas"
    id = Column(Integer, primary_key=True)
    operador_id = Column(Integer, index=True, nullable=False)
    aberto_em = Column(DateTime(timezone=True), default=agora)
    fechado_em = Column(DateTime(timezone=True), nullable=True)
    valor_abertura = Column(Float, default=0.0)
    valor_esperado = Column(Float, nullable=True)
    valor_contado = Column(Float, nullable=True)
    observacao = Column(String, nullable=True)
    status = Column(String, default="ABERTO")            # ABERTO ou FECHADO


class MovCaixaModel(Base):
    __tablename__ = "mov_caixa"
    id = Column(Integer, primary_key=True)
    caixa_id = Column(Integer, index=True, nullable=False)
    tipo = Column(String, nullable=False)                # SANGRIA ou SUPRIMENTO
    valor = Column(Float, nullable=False)
    motivo = Column(String, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora)


class MovEstoqueModel(Base):
    __tablename__ = "mov_estoque"
    id = Column(Integer, primary_key=True)
    produto_id = Column(Integer, index=True, nullable=False)
    tipo = Column(String, nullable=False)                # ENTRADA, SAIDA, AJUSTE, PERDA
    quantidade = Column(Float, nullable=False)           # com sinal
    saldo_apos = Column(Float, nullable=True)
    motivo = Column(String, nullable=True)
    usuario_id = Column(Integer, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora, index=True)


class AuditoriaModel(Base):
    __tablename__ = "auditoria"
    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, nullable=True)
    usuario_nome = Column(String, nullable=True)
    acao = Column(String, nullable=False, index=True)
    detalhe = Column(String, nullable=True)
    criado_em = Column(DateTime(timezone=True), default=agora, index=True)


def cfg_get(db: Session, chave: str, padrao=None):
    c = db.get(ConfigModel, chave)
    return c.valor if c is not None and c.valor is not None else padrao


def cfg_num(db: Session, chave: str, padrao: float) -> float:
    try:
        return float(cfg_get(db, chave, padrao))
    except (TypeError, ValueError):
        return float(padrao)


def auditar(db: Session, user, acao: str, detalhe: str = "") -> None:
    """Registra na auditoria (grava junto com a operação, no mesmo commit)."""
    db.add(AuditoriaModel(usuario_id=getattr(user, "id", None), usuario_nome=getattr(user, "nome", "sistema"),
                          acao=acao, detalhe=(detalhe or "")[:500]))


def registrar_mov(db: Session, prod, tipo: str, qtd: float, motivo: str, user) -> None:
    db.add(MovEstoqueModel(produto_id=prod.id, tipo=tipo, quantidade=round(qtd, 4),
                           saldo_apos=round(prod.quantidade_atual or 0.0, 4), motivo=(motivo or "")[:200],
                           usuario_id=getattr(user, "id", None)))


def registrar_pagamento(db: Session, pedido, valor: float, forma: str, user) -> None:
    db.add(PagamentoModel(pedido_id=pedido.id, valor=round(valor, 2), forma=forma, usuario_id=getattr(user, "id", None)))


def _sql_padrao(v):
    if isinstance(v, Enum):
        v = v.value
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def migrar_colunas():
    """Acrescenta colunas novas em tabelas já existentes (bancos criados por versões anteriores)."""
    insp = inspect(engine)
    existentes_t = set(insp.get_table_names())
    with engine.begin() as con:
        for tabela in Base.metadata.sorted_tables:
            if tabela.name not in existentes_t:
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela.name)}
            for col in tabela.columns:
                if col.name in existentes:
                    continue
                padrao = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    padrao = f" DEFAULT {_sql_padrao(col.default.arg)}"
                tipo = col.type.compile(dialect=engine.dialect)
                con.exec_driver_sql(f"ALTER TABLE {tabela.name} ADD COLUMN {col.name} {tipo}{padrao}")
                print(f"[INFO] Coluna adicionada: {tabela.name}.{col.name}")


def preparar_banco():
    """Cria as tabelas. Se o banco veio de uma versão antiga (coluna `email`), guarda cópia e recria."""
    caminho = Path(engine.url.database).resolve()
    print(f"[INFO] ConnectFood v3.0 | banco em uso: {caminho}")
    insp = inspect(engine)
    if "usuarios" in insp.get_table_names():
        colunas = {c["name"] for c in insp.get_columns("usuarios")}
        if "usuario" not in colunas:
            engine.dispose()
            backup = caminho.with_name(f"{caminho.stem}.antigo-{agora():%Y%m%d%H%M%S}.db")
            shutil.copyfile(caminho, backup)
            Base.metadata.drop_all(bind=engine)
            print(f"[AVISO] Banco em formato antigo. Cópia salva em {backup.name}; tabelas recriadas do zero.")
    Base.metadata.create_all(bind=engine)
    migrar_colunas()


preparar_banco()


# ==========================================
# SCHEMAS (Pydantic v2)
# ==========================================
class UserCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    usuario: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9._-]+$")
    senha: str = Field(min_length=6, max_length=128)
    role: UserRole
    trocar_senha: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    id: int
    nome: str
    role: UserRole
    trocar_senha: bool = False


FormaPagamento = Literal["DINHEIRO", "PIX", "CARTAO_DEBITO", "CARTAO_CREDITO", "A_PRAZO"]


class ProductCreate(BaseModel):
    codigo_barras: str = Field(min_length=1, max_length=64)
    nome: str = Field(min_length=1, max_length=200)
    tipo: Literal["PRATO", "LANCHE", "BEBIDA", "SOBREMESA", "INGREDIENTE", "COMBO", "SERVICO", "OUTRO"] = "PRATO"
    unidade: Literal["UN", "M2", "ML", "KG"] = "UN"
    silhueta: Optional[str] = Field(None, pattern=r"^[0-9a-f]{576}$")
    espessura_mm: Optional[float] = Field(None, gt=0)
    cor: Optional[str] = Field(None, max_length=60)
    quantidade_atual: float = Field(0, ge=0)
    estoque_minimo: float = Field(0, ge=0)
    preco_custo: float = Field(0, ge=0)
    preco_unitario: float = Field(ge=0)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    codigo_barras: str
    nome: str
    tipo: Optional[str] = "PRATO"
    unidade: Optional[str] = "UN"
    espessura_mm: Optional[float] = None
    cor: Optional[str] = None
    silhueta: Optional[str] = None
    quantidade_atual: float
    quantidade_reservada: float
    estoque_minimo: Optional[float] = 0
    preco_custo: Optional[float] = 0
    preco_unitario: float


class EntradaEstoque(BaseModel):
    quantidade: float = Field(gt=0)
    custo_unitario: Optional[float] = Field(None, ge=0)
    fornecedor: Optional[str] = Field(None, max_length=120)
    documento: Optional[str] = Field(None, max_length=60)


class ClienteCreate(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    documento: Optional[str] = Field(None, max_length=30)
    telefone: Optional[str] = Field(None, max_length=30)
    endereco: Optional[str] = Field(None, max_length=300)
    bairro: Optional[str] = Field(None, max_length=120)


class ClienteOut(ClienteCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class OrderItemCreate(BaseModel):
    produto_id: int
    quantidade: int = Field(gt=0)
    largura_mm: Optional[float] = Field(None, gt=0)
    altura_mm: Optional[float] = Field(None, gt=0)


class OrderCreate(BaseModel):
    cliente_id: Optional[int] = None
    cliente_nome: str = Field("Consumidor", max_length=200)
    tipo_entrega: Literal["ENTREGA", "RETIRADA", "TRANSPORTADORA"] = "ENTREGA"
    endereco_entrega: str = Field("", max_length=300)
    rota_bairro: str = Field("", max_length=120)
    rota_id: Optional[int] = None
    transportadora: str = Field("", max_length=120)
    desconto: float = Field(0, ge=0)
    forma_pagamento: Optional[FormaPagamento] = None
    valor_recebido: Optional[float] = Field(None, ge=0)
    observacao: Optional[str] = Field(None, max_length=300)
    latitude_entrega: Optional[float] = Field(None, ge=-90, le=90)
    longitude_entrega: Optional[float] = Field(None, ge=-180, le=180)
    orcamento: bool = False
    separar_agora: bool = False
    vencimento: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    itens: List[OrderItemCreate] = Field(min_length=1)


class PagamentoRequest(BaseModel):
    forma_pagamento: FormaPagamento
    valor_recebido: Optional[float] = Field(None, ge=0)
    vencimento: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    produto_id: int
    quantidade: int
    largura_mm: Optional[float] = None
    altura_mm: Optional[float] = None
    consumo: Optional[float] = None
    preco_unitario: Optional[float] = None
    subtotal: Optional[float] = None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    codigo_pedido: str
    cliente_id: Optional[int] = None
    cliente_nome: str
    tipo_entrega: Optional[str] = "ENTREGA"
    endereco_entrega: str
    rota_bairro: str
    rota_id: Optional[int] = None
    transportadora: Optional[str] = None
    rastreio: Optional[str] = None
    status: OrderStatus
    criado_em: datetime
    motorista_id: Optional[int] = None
    desconto: Optional[float] = 0
    total: Optional[float] = 0
    taxa_entrega: Optional[float] = 0
    latitude_entrega: Optional[float] = None
    longitude_entrega: Optional[float] = None
    forma_pagamento: Optional[str] = None
    pago: Optional[bool] = False
    valor_pago: Optional[float] = 0
    vencimento: Optional[str] = None
    observacao: Optional[str] = None
    itens: List[OrderItemOut]


class AtribuirRotaRequest(BaseModel):
    motorista_id: int


class RotaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    bairros: str = Field("", max_length=3000)        # um por linha (ou separados por vírgula)
    motorista_id: Optional[int] = None
    ativa: bool = True
    taxa: float = Field(0, ge=0, le=1000)


class RotaOut(BaseModel):
    id: int
    nome: str
    bairros: List[str]
    motorista_id: Optional[int] = None
    ativa: bool
    taxa: float = 0
    prontos: int = 0


class DespacharRotaIn(BaseModel):
    motorista_id: Optional[int] = None


class DespacharTransportadoraIn(BaseModel):
    transportadora: Optional[str] = Field(None, max_length=120)
    rastreio: Optional[str] = Field(None, max_length=120)


class TelemetriaBordoRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    velocidade: float = Field(ge=0, le=400)
    precisao: Optional[float] = Field(None, ge=0)
    rumo: Optional[float] = Field(None, ge=0, le=360)
    bateria: Optional[float] = Field(None, ge=0, le=100)


class ValidarEntregaRequest(BaseModel):
    codigo_barras_lido: str = Field(min_length=1)


# ==========================================
# APP E DEPENDÊNCIAS
# ==========================================
app = FastAPI(title="ConnectFood", version="3.0")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def criar_token(user: UserModel, dias: int = 0) -> str:
    validade = timedelta(days=dias) if dias else timedelta(minutes=TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(user.id), "exp": agora() + validade}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _usuario_do_token(token: str, db: Session) -> UserModel:
    erro = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = int(jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise erro
    user = db.get(UserModel, user_id)
    if not user or user.ativo is False:
        raise erro
    return user


def assinatura_suspensa(db: Session) -> bool:
    c = db.get(ConfigModel, "suspenso")
    return bool(c and c.valor == "1")


def exigir_assinatura_ativa(db: Session) -> None:
    if assinatura_suspensa(db):
        raise HTTPException(status_code=402, detail="Assinatura suspensa. Entre em contato com o suporte ConnectFood.")


def usuario_atual(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> UserModel:
    user = _usuario_do_token(token, db)
    exigir_assinatura_ativa(db)
    return user


def exigir_perfis(*perfis: UserRole):
    """Dependência que exige que o usuário autenticado tenha um dos perfis."""
    def verificador(user: UserModel = Depends(usuario_atual)) -> UserModel:
        if user.role not in perfis:
            raise HTTPException(status_code=403, detail="Sem permissão para esta operação.")
        return user
    return verificador


def buscar_pedido(db: Session, pedido_id: int) -> OrderModel:
    pedido = db.get(OrderModel, pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    return pedido


# ==========================================
# 1. AUTENTICAÇÃO E USUÁRIOS
# ==========================================
@app.post("/api/v1/usuarios", status_code=status.HTTP_201_CREATED, tags=["Usuários"])
def criar_usuario(
    user: UserCreate,
    db: Session = Depends(get_db),
    token: Optional[str] = Depends(oauth2_opcional),
):
    role = user.role
    primeiro = db.query(UserModel).count() == 0
    if primeiro:
        role = UserRole.ADMIN  # bootstrap: o primeiro usuário é sempre administrador
    else:
        if not token:
            raise HTTPException(status_code=401, detail="Autenticação necessária.")
        if _usuario_do_token(token, db).role != UserRole.ADMIN:
            raise HTTPException(status_code=403, detail="Apenas administradores criam usuários.")

    novo = UserModel(nome=user.nome, usuario=user.usuario.lower(),
                     senha_hash=hash_password(user.senha), role=role,
                     trocar_senha=bool(user.trocar_senha) and not primeiro)
    db.add(novo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Nome de usuário já cadastrado.")
    return {"mensagem": "Usuário criado com sucesso!", "id": novo.id, "role": novo.role}


_TENTATIVAS: dict = {}
LIMITE_TENTATIVAS, JANELA_SEGUNDOS = 5, 300


def _checar_bloqueio(chave: str) -> None:
    agora_s = time.time()
    recentes = [t for t in _TENTATIVAS.get(chave, []) if agora_s - t < JANELA_SEGUNDOS]
    _TENTATIVAS[chave] = recentes
    if len(recentes) >= LIMITE_TENTATIVAS:
        espera = max(int(JANELA_SEGUNDOS - (agora_s - recentes[0])), 1)
        raise HTTPException(status_code=429, detail=f"Muitas tentativas de login. Tente de novo em {espera} segundos.")


def _registrar_falha(chave: str) -> None:
    if len(_TENTATIVAS) > 5000:
        _TENTATIVAS.clear()
    _TENTATIVAS.setdefault(chave, []).append(time.time())


@app.post("/api/v1/auth/login", response_model=TokenResponse, tags=["Usuários"])
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """`username` = nome de usuário. Escopos: `lembrar` (30 dias) e `admin` (acesso do administrador).
    Após 5 erros em 5 minutos o login daquele usuário e aparelho é bloqueado por um tempo."""
    nome = form.username.strip().lower()
    chave = f"{request.client.host if request.client else '?'}|{nome}"
    _checar_bloqueio(chave)
    user = db.query(UserModel).filter(UserModel.usuario == nome).first()
    if not user or not verify_password(form.password, user.senha_hash):
        _registrar_falha(chave)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    _TENTATIVAS.pop(chave, None)
    exigir_assinatura_ativa(db)
    if user.ativo is False:
        raise HTTPException(status_code=403, detail="Usuário desativado. Fale com o administrador.")
    eh_admin = user.role == UserRole.ADMIN
    if eh_admin != ("admin" in form.scopes):
        raise HTTPException(
            status_code=403,
            detail="Administradores entram pelo link Acesso do administrador." if eh_admin
            else "Este acesso é exclusivo para administradores.",
        )
    return TokenResponse(access_token=criar_token(user, 30 if "lembrar" in form.scopes else 0), id=user.id,
                         nome=user.nome, role=user.role, trocar_senha=bool(user.trocar_senha))


# ==========================================
# 2. PRODUTOS (Catálogo & Estoque)
# ==========================================
@app.post("/api/v1/produtos", status_code=status.HTTP_201_CREATED, response_model=ProductOut, tags=["Produtos"])
def cadastrar_produto(
    prod: ProductCreate,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    novo = ProductModel(**prod.model_dump())
    db.add(novo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Código de barras já cadastrado.")
    db.refresh(novo)
    return novo


class SilhuetaIn(BaseModel):
    silhueta: Optional[str] = Field(None, pattern=r"^[0-9a-f]{576}$")


@app.patch("/api/v1/produtos/{produto_id}/silhueta", tags=["Produtos"])
def definir_silhueta(
    produto_id: int,
    dados: SilhuetaIn,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    prod = db.get(ProductModel, produto_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Produto não encontrado.")
    prod.silhueta = dados.silhueta
    db.commit()
    return {"ok": True}


@app.get("/api/v1/produtos", response_model=List[ProductOut], tags=["Produtos"])
def listar_produtos(_: UserModel = Depends(usuario_atual), db: Session = Depends(get_db)):
    return db.query(ProductModel).order_by(ProductModel.nome).all()


@app.delete("/api/v1/produtos/{produto_id}", tags=["Produtos"])
def deletar_produto(
    produto_id: int,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    prod = db.get(ProductModel, produto_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Produto não encontrado.")
    if db.query(OrderItemModel).filter(OrderItemModel.produto_id == produto_id).first():
        raise HTTPException(status_code=409, detail="Produto vinculado a pedidos; não pode ser removido.")

    db.delete(prod)
    db.commit()
    return {"mensagem": "Produto removido com sucesso."}


# ==========================================
# 3. PEDIDOS E RESERVA
# ==========================================
def calcular_consumo(prod: ProductModel, item: OrderItemCreate) -> float:
    """Quanto do estoque o item consome: unidades, ou quilos quando o item é vendido por peso (gramas na balança)."""
    if prod.unidade == "ML":    # por peso / a quilo: o peso em gramas vem em largura_mm
        if not item.largura_mm:
            raise HTTPException(status_code=400, detail=f"Informe o peso em gramas para {prod.nome}.")
        return round(item.largura_mm / 1000 * item.quantidade, 4)
    return float(item.quantidade)


def validar_pagamento(forma, recebido, total):
    if forma == "DINHEIRO" and recebido is not None and recebido + 1e-9 < total:
        raise HTTPException(status_code=400, detail="Valor recebido menor que o total da venda.")
    return round(recebido - total, 2) if forma == "DINHEIRO" and recebido is not None else 0.0


@app.post("/api/v1/pedidos", status_code=status.HTTP_201_CREATED, tags=["Pedidos"])
def criar_pedido(
    order: OrderCreate,
    vendedor: UserModel = Depends(exigir_perfis(UserRole.VENDEDOR, UserRole.ADMIN, UserRole.GARCOM, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    rota = None
    if order.tipo_entrega == "ENTREGA":
        if not order.endereco_entrega.strip():
            raise HTTPException(status_code=400, detail="Informe o endereço para entrega.")
        rota = db.get(RotaModel, order.rota_id) if order.rota_id else _rota_por_bairro(db, order.rota_bairro)
        if rota is not None and not rota.ativa:
            rota = None
        if db.query(RotaModel).filter(RotaModel.ativa.is_(True)).count() > 0:
            if rota is None:
                raise HTTPException(status_code=400, detail="Escolha a rota de entrega.")
        elif not order.rota_bairro.strip():
            raise HTTPException(status_code=400, detail="Informe o bairro para entrega.")
    elif order.tipo_entrega == "TRANSPORTADORA" and not order.transportadora.strip():
        raise HTTPException(status_code=400, detail="Informe a transportadora.")
    if not order.orcamento and not order.forma_pagamento:
        raise HTTPException(status_code=400, detail="Informe a forma de pagamento.")
    if vendedor.role == UserRole.GARCOM:   # garçom lança a conta da mesa; quem recebe é o caixa
        if order.desconto > 0:
            raise HTTPException(status_code=403, detail="Desconto só pode ser dado pelo caixa ou por um administrador.")
        if not order.orcamento:
            if order.forma_pagamento != "A_PRAZO":
                raise HTTPException(status_code=403, detail="O garçom lança a conta da mesa; o pagamento é feito no caixa.")
            order.vencimento = datetime.now().date().isoformat()
    if (not order.orcamento and order.forma_pagamento not in (None, "A_PRAZO")
            and cfg_get(db, "exigir_caixa", "0") == "1" and not _caixa_aberto(db, vendedor.id)):
        raise HTTPException(status_code=409, detail="Abra o caixa antes de registrar vendas (aba Caixa).")

    itens, subtotal, baixas = [], 0.0, []
    for item in order.itens:
        prod = (db.query(ProductModel).filter(ProductModel.id == item.produto_id)
                .with_for_update().first())
        if not prod:
            raise HTTPException(status_code=404, detail=f"Produto ID {item.produto_id} não encontrado.")
        consumo = calcular_consumo(prod, item)
        controla = prod.tipo != "SERVICO"
        if controla and not order.orcamento:
            if (prod.quantidade_atual - prod.quantidade_reservada) + 1e-9 < consumo:
                raise HTTPException(status_code=400, detail=f"Estoque insuficiente para {prod.nome}.")
            prod.quantidade_reservada += consumo
            baixas.append((prod, consumo))
        sub = round(consumo * prod.preco_unitario, 2)
        subtotal += sub
        itens.append(OrderItemModel(
            produto_id=prod.id, quantidade=item.quantidade, largura_mm=item.largura_mm,
            altura_mm=item.altura_mm, consumo=consumo, preco_unitario=prod.preco_unitario, subtotal=sub,
            custo_unitario=prod.preco_custo))

    if order.desconto > subtotal + 1e-9:
        raise HTTPException(status_code=400, detail="O desconto não pode ser maior que o subtotal.")
    limite = cfg_num(db, "desconto_max_vendedor", 100.0)
    if vendedor.role != UserRole.ADMIN and order.desconto > subtotal * limite / 100 + 1e-9:
        raise HTTPException(status_code=403, detail=f"Desconto acima do limite de {limite:g}% para o seu perfil. Peça a um administrador.")
    venc = None
    if not order.orcamento and order.forma_pagamento == "A_PRAZO":
        venc = order.vencimento or (datetime.now() + timedelta(days=int(cfg_num(db, "prazo_padrao_dias", 30)))).date().isoformat()
    taxa = round(float(rota.taxa or 0), 2) if (rota is not None and order.tipo_entrega == "ENTREGA") else 0.0
    total = round(subtotal - order.desconto + taxa, 2)
    troco = 0.0 if order.orcamento else validar_pagamento(order.forma_pagamento, order.valor_recebido, total)

    separar = order.separar_agora and not order.orcamento
    if separar and not (vendedor.role == UserRole.ADMIN or config_ativa(db, "vendedor_separa")):
        raise HTTPException(status_code=403, detail="A separação junto com a venda não está liberada para o seu perfil.")
    if separar:   # separa na hora: baixa o estoque que acabou de ser reservado
        for prod, consumo in baixas:
            prod.quantidade_atual -= consumo
            prod.quantidade_reservada -= consumo
    if order.orcamento:
        status_inicial = OrderStatus.ORCAMENTO
    else:
        status_inicial = OrderStatus.SEPARADO_E_ETIQUETADO if separar else OrderStatus.PENDENTE_SEPARACAO

    prefixo = "ORC" if order.orcamento else "PED"
    codigo = f"{prefixo}-{agora():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:4].upper()}"
    novo = OrderModel(
        codigo_pedido=codigo, cliente_id=order.cliente_id, cliente_nome=order.cliente_nome.strip() or "Consumidor",
        tipo_entrega=order.tipo_entrega,
        endereco_entrega="" if order.tipo_entrega == "RETIRADA" else order.endereco_entrega.strip(),
        rota_bairro=(rota.nome if rota else (order.rota_bairro.strip() if order.tipo_entrega == "ENTREGA" else "")),
        rota_id=rota.id if rota else None,
        transportadora=order.transportadora.strip() if order.tipo_entrega == "TRANSPORTADORA" else None,
        vendedor_id=vendedor.id,
        status=status_inicial,
        desconto=order.desconto, total=total, taxa_entrega=taxa,
        latitude_entrega=order.latitude_entrega if order.tipo_entrega == "ENTREGA" else None,
        longitude_entrega=order.longitude_entrega if order.tipo_entrega == "ENTREGA" else None,
        forma_pagamento=None if order.orcamento else order.forma_pagamento,
        valor_recebido=order.valor_recebido,
        pago=(not order.orcamento) and order.forma_pagamento not in (None, "A_PRAZO"),
        observacao=order.observacao, vencimento=venc, itens=itens)
    db.add(novo)
    db.flush()
    if separar:
        for prod, consumo in baixas:
            registrar_mov(db, prod, "SAIDA", -consumo, f"Venda {codigo}", vendedor)
    if not order.orcamento and order.forma_pagamento != "A_PRAZO":
        registrar_pagamento(db, novo, total, order.forma_pagamento, vendedor)
    if order.desconto > 0:
        auditar(db, vendedor, "DESCONTO", f"{codigo}: {order.desconto:.2f} sobre {subtotal:.2f}")
    db.commit()
    return {"mensagem": "Orçamento salvo!" if order.orcamento else "Venda registrada e estoque reservado!",
            "id": novo.id, "codigo_pedido": codigo, "total": total, "troco": troco, "separado": separar}


@app.get("/api/v1/pedidos/pendentes", response_model=List[OrderOut], tags=["Pedidos"])
def listar_pedidos_pendentes(
    _: UserModel = Depends(exigir_perfis(UserRole.ESTOQUE, UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    return (db.query(OrderModel)
            .filter(OrderModel.status == OrderStatus.PENDENTE_SEPARACAO)
            .order_by(OrderModel.criado_em)
            .all())


@app.post("/api/v1/pedidos/{pedido_id}/separar", tags=["Pedidos"])
def confirmar_separacao(
    pedido_id: int,
    user: UserModel = Depends(exigir_perfis(UserRole.ESTOQUE, UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.status not in (OrderStatus.PENDENTE_SEPARACAO, OrderStatus.EM_SEPARACAO):
        # Evita baixar o estoque duas vezes para o mesmo pedido
        raise HTTPException(status_code=409, detail=f"Pedido já está em '{pedido.status.value}'.")

    for item in pedido.itens:
        if item.produto.tipo == "SERVICO":
            continue
        qtd = item.consumo if item.consumo is not None else item.quantidade
        item.produto.quantidade_atual -= qtd
        item.produto.quantidade_reservada -= qtd
        registrar_mov(db, item.produto, "SAIDA", -qtd, f"Separação {pedido.codigo_pedido}", user)

    pedido.status = OrderStatus.SEPARADO_E_ETIQUETADO
    db.commit()
    return {"mensagem": "Separação confirmada e estoque baixado!", "codigo_pedido": pedido.codigo_pedido}


# ==========================================
# 4. LOGÍSTICA E COMPUTADOR DE BORDO (TACOM)
# ==========================================
@app.patch("/api/v1/pedidos/{pedido_id}/atribuir-rota", tags=["Logística"])
def atribuir_rota(
    pedido_id: int,
    dados: AtribuirRotaRequest,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.status != OrderStatus.SEPARADO_E_ETIQUETADO:
        raise HTTPException(status_code=409, detail="Só é possível atribuir rota a pedidos separados e etiquetados.")
    if pedido.tipo_entrega in ("RETIRADA", "TRANSPORTADORA"):
        raise HTTPException(status_code=409, detail="Pedido de retirada ou de transportadora não vai para rota de entrega.")

    motorista = db.get(UserModel, dados.motorista_id)
    if not motorista or motorista.role != UserRole.MOTORISTA:
        raise HTTPException(status_code=404, detail="Motorista não encontrado.")

    pedido.motorista_id = motorista.id
    pedido.status = OrderStatus.EM_ROTA
    db.commit()
    return {"mensagem": f"Pedido {pedido.codigo_pedido} atribuído à rota de {motorista.nome}."}


def _norm(txt: str) -> str:
    return unicodedata.normalize("NFKD", txt or "").encode("ascii", "ignore").decode().strip().lower()


def _lista_bairros(txt: str) -> List[str]:
    vistos, saida = set(), []
    for b in re.split(r"[\n,;]+", txt or ""):
        b = b.strip()
        if b and b.lower() not in vistos:
            vistos.add(b.lower())
            saida.append(b)
    return saida


def _rota_por_bairro(db: Session, bairro: str) -> Optional[RotaModel]:
    alvo = _norm(bairro)
    if not alvo:
        return None
    for r in db.query(RotaModel).filter(RotaModel.ativa.is_(True)).order_by(RotaModel.nome).all():
        if alvo in {_norm(b) for b in _lista_bairros(r.bairros)}:
            return r
    return None


def _rota_out(r: RotaModel, prontos: int = 0) -> RotaOut:
    return RotaOut(id=r.id, nome=r.nome, bairros=_lista_bairros(r.bairros), motorista_id=r.motorista_id, ativa=bool(r.ativa), taxa=float(r.taxa or 0), prontos=prontos)


def _validar_motorista(db: Session, motorista_id: Optional[int]) -> None:
    if motorista_id is not None:
        m = db.get(UserModel, motorista_id)
        if not m or m.role != UserRole.MOTORISTA:
            raise HTTPException(status_code=404, detail="Motorista não encontrado.")


@app.get("/api/v1/rotas", response_model=List[RotaOut], tags=["Logística"])
def listar_rotas(
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.ESTOQUE)),
    db: Session = Depends(get_db),
):
    prontos: Dict[int, int] = {}
    for (rid,) in db.query(OrderModel.rota_id).filter(
            OrderModel.status == OrderStatus.SEPARADO_E_ETIQUETADO, OrderModel.tipo_entrega == "ENTREGA",
            OrderModel.rota_id.isnot(None)).all():
        prontos[rid] = prontos.get(rid, 0) + 1
    return [_rota_out(r, prontos.get(r.id, 0)) for r in db.query(RotaModel).order_by(RotaModel.nome).all()]


@app.post("/api/v1/rotas", response_model=RotaOut, status_code=201, tags=["Logística"])
def criar_rota(dados: RotaIn, _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    nome = dados.nome.strip()
    if any(_norm(r.nome) == _norm(nome) for r in db.query(RotaModel).all()):
        raise HTTPException(status_code=400, detail="Já existe uma rota com este nome.")
    _validar_motorista(db, dados.motorista_id)
    r = RotaModel(nome=nome, bairros="\n".join(_lista_bairros(dados.bairros)), motorista_id=dados.motorista_id, ativa=dados.ativa, taxa=dados.taxa)
    db.add(r)
    db.commit()
    db.refresh(r)
    return _rota_out(r)


@app.put("/api/v1/rotas/{rota_id}", response_model=RotaOut, tags=["Logística"])
def editar_rota(rota_id: int, dados: RotaIn, _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    r = db.get(RotaModel, rota_id)
    if not r:
        raise HTTPException(status_code=404, detail="Rota não encontrada.")
    nome = dados.nome.strip()
    if any(o.id != r.id and _norm(o.nome) == _norm(nome) for o in db.query(RotaModel).all()):
        raise HTTPException(status_code=400, detail="Já existe uma rota com este nome.")
    _validar_motorista(db, dados.motorista_id)
    r.nome, r.bairros, r.motorista_id, r.ativa = nome, "\n".join(_lista_bairros(dados.bairros)), dados.motorista_id, dados.ativa
    r.taxa = dados.taxa
    db.commit()
    return _rota_out(r)


@app.delete("/api/v1/rotas/{rota_id}", tags=["Logística"])
def remover_rota(rota_id: int, _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    r = db.get(RotaModel, rota_id)
    if not r:
        raise HTTPException(status_code=404, detail="Rota não encontrada.")
    db.delete(r)     # os pedidos antigos guardam o nome da rota e não são afetados
    db.commit()
    return {"mensagem": "Rota removida."}


@app.post("/api/v1/rotas/{rota_id}/despachar", tags=["Logística"])
def despachar_rota(
    rota_id: int,
    dados: DespacharRotaIn,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    """Envia de uma vez todos os pedidos prontos da rota para um motorista."""
    rota = db.get(RotaModel, rota_id)
    if not rota:
        raise HTTPException(status_code=404, detail="Rota não encontrada.")
    mid = dados.motorista_id or rota.motorista_id
    if not mid:
        raise HTTPException(status_code=400, detail="Escolha um motorista (ou defina um motorista padrão para a rota).")
    _validar_motorista(db, mid)
    motorista = db.get(UserModel, mid)
    pedidos = db.query(OrderModel).filter(
        OrderModel.rota_id == rota.id, OrderModel.status == OrderStatus.SEPARADO_E_ETIQUETADO,
        OrderModel.tipo_entrega == "ENTREGA").all()
    if not pedidos:
        raise HTTPException(status_code=409, detail="Nenhum pedido pronto nesta rota.")
    for p in pedidos:
        p.motorista_id, p.status = motorista.id, OrderStatus.EM_ROTA
    db.commit()
    return {"mensagem": f"{len(pedidos)} pedido(s) da rota {rota.nome} enviados com {motorista.nome}.", "quantidade": len(pedidos)}


@app.post("/api/v1/pedidos/{pedido_id}/despachar-transportadora", tags=["Pedidos"])
def despachar_transportadora(
    pedido_id: int,
    dados: DespacharTransportadoraIn,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.ESTOQUE)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.tipo_entrega != "TRANSPORTADORA" or pedido.status != OrderStatus.SEPARADO_E_ETIQUETADO:
        raise HTTPException(status_code=409, detail="Só pedidos de transportadora já separados podem ser despachados.")
    if dados.transportadora and dados.transportadora.strip():
        pedido.transportadora = dados.transportadora.strip()
    pedido.rastreio = (dados.rastreio or "").strip() or None
    pedido.status = OrderStatus.CONCLUIDO
    db.commit()
    return {"mensagem": f"Pedido {pedido.codigo_pedido} despachado pela transportadora {pedido.transportadora or ''}.".replace("  ", " ")}


@app.post("/api/v1/bordo/sincronizar", tags=["Logística"])
def sincronizar_bordo(
    dados: TelemetriaBordoRequest,
    motorista: UserModel = Depends(exigir_perfis(UserRole.MOTORISTA)),
    db: Session = Depends(get_db),
):
    """Heartbeat enviado pelo tablet do motorista a cada poucos segundos."""
    bordo = db.query(ComputadorBordoModel).filter(
        ComputadorBordoModel.motorista_id == motorista.id
    ).first()
    if not bordo:
        # Valores explícitos: defaults do ORM só são aplicados no flush (evita None > float)
        bordo = ComputadorBordoModel(motorista_id=motorista.id, velocidade_maxima_jornada=0.0)
        db.add(bordo)

    pedido_ativo = db.query(OrderModel).filter(
        OrderModel.motorista_id == motorista.id,
        OrderModel.status == OrderStatus.EM_ROTA,
    ).order_by(OrderModel.id).first()

    anterior = _utc(bordo.atualizado_em)
    if anterior and anterior.astimezone().date() < datetime.now().astimezone().date():
        bordo.velocidade_maxima_jornada = 0.0   # novo dia = nova jornada
    bordo.ultima_latitude = dados.latitude
    bordo.ultima_longitude = dados.longitude
    bordo.velocidade_atual = dados.velocidade
    bordo.velocidade_maxima_jornada = max(bordo.velocidade_maxima_jornada or 0.0, dados.velocidade)
    bordo.pedido_ativo_id = pedido_ativo.id if pedido_ativo else None
    bordo.status_atual = StatusComputadorBordo.ROTA_ATIVA if pedido_ativo else StatusComputadorBordo.OCIOSO
    bordo.bateria, bordo.precisao, bordo.rumo = dados.bateria, dados.precisao, dados.rumo
    bordo.atualizado_em = agora()
    if anterior is None or (agora() - anterior).total_seconds() >= 10:   # histórico: no máx. 1 ponto a cada 10 s
        db.add(TelemetriaModel(motorista_id=motorista.id, pedido_id=bordo.pedido_ativo_id,
                               latitude=dados.latitude, longitude=dados.longitude, velocidade=dados.velocidade,
                               precisao=dados.precisao, rumo=dados.rumo, bateria=dados.bateria))
    if random.random() < 0.01:   # limpeza ocasional: guarda 30 dias
        db.query(TelemetriaModel).filter(TelemetriaModel.criado_em < agora() - timedelta(days=30)).delete()
    db.commit()

    return {
        "status_computador": bordo.status_atual,
        "velocidade_maxima": bordo.velocidade_maxima_jornada,
        "pedido_ativo": pedido_ativo.codigo_pedido if pedido_ativo else None,
        "cliente": pedido_ativo.cliente_nome if pedido_ativo else "Nenhum",
        "destino": pedido_ativo.endereco_entrega if pedido_ativo else "Aguardando Rota",
        "alerta_velocidade": dados.velocidade > cfg_num(db, "limite_velocidade", VELOCIDADE_LIMITE_KMH),
    }


@app.post("/api/v1/bordo/validar-entrega", tags=["Logística"])
def validar_entrega_bordo(
    dados: ValidarEntregaRequest,
    motorista: UserModel = Depends(exigir_perfis(UserRole.MOTORISTA)),
    db: Session = Depends(get_db),
):
    """Valida a entrega bipando a etiqueta no tablet."""
    pedidos = db.query(OrderModel).filter(
        OrderModel.motorista_id == motorista.id,
        OrderModel.status == OrderStatus.EM_ROTA,
    ).all()
    if not pedidos:
        raise HTTPException(status_code=404, detail="Nenhum pedido em rota para este motorista.")

    # Aceita a etiqueta de qualquer pedido em rota do motorista (não apenas o primeiro)
    pedido = next((p for p in pedidos if dados.codigo_barras_lido == f"{p.codigo_pedido}-V01"), None)
    if not pedido:
        raise HTTPException(status_code=400, detail="Código de barras da etiqueta inválido!")

    pedido.status = OrderStatus.CONCLUIDO
    db.commit()
    return {"mensagem": "Entrega validada e concluída com sucesso!", "codigo_pedido": pedido.codigo_pedido}


# ==========================================
# 5. ETIQUETA (HTML / Code128)
# ==========================================
ETIQUETA_LARGURA_MM, ETIQUETA_ALTURA_MM = 100, 80   # etiqueta 10 x 8 cm (Argox OS-214 Plus)

ETIQUETA_CSS = """
@page { size: 100mm 80mm; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: #fff; }
body { width: 100mm; height: 80mm; font-family: Arial, Helvetica, sans-serif; color: #000; }
.box { width: 100mm; height: 80mm; padding: 3mm 4mm; display: flex; flex-direction: column; overflow: hidden; }
.header { border: 0.5mm solid #000; padding: 1mm 2mm; font-size: 14pt; font-weight: 800; text-transform: uppercase;
          text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.info { margin-top: 1.5mm; font-size: 9.5pt; line-height: 1.25; flex: 1; min-height: 0; overflow: hidden; }
.l1 { display: flex; justify-content: space-between; align-items: baseline; gap: 3mm; }
.ped { font-size: 13pt; font-weight: 800; white-space: nowrap; }
.cl, .dest { display: -webkit-box; -webkit-box-orient: vertical; overflow: hidden; }
.cl { -webkit-line-clamp: 1; font-weight: 700; }
.dest { -webkit-line-clamp: 2; }
.itens { margin-top: 1mm; border-top: 0.3mm dashed #000; padding-top: 1mm; font-size: 9pt; line-height: 1.25; }
.itens div { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.barcode { text-align: center; border-top: 0.3mm dashed #000; padding-top: 1.5mm; }
.barcode svg { width: 92mm; height: 14mm; display: block; margin: 0 auto; }
.barcode .cod { font-size: 9pt; letter-spacing: 0.4pt; margin-top: 0.5mm; }
"""

# Code 128 (conjunto B): gerado aqui mesmo, sem internet e sem biblioteca externa.
_C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 "
         "123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 "
         "232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 "
         "313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 "
         "111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
         "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 "
         "114311 411113 411311 113141 114131 311141 411131 211412 211214 211232").split()
_C128_FIM = "2331112"


def code128_svg(texto: str) -> str:
    texto = "".join(c if 32 <= ord(c) < 127 else "?" for c in texto)
    valores = [104] + [ord(c) - 32 for c in texto]                      # 104 = início (conjunto B)
    valores.append((valores[0] + sum(v * i for i, v in enumerate(valores[1:], 1))) % 103)   # dígito verificador
    larguras = "".join(_C128[v] for v in valores) + _C128_FIM
    x, retangulos = 10, []                                              # 10 módulos de margem de silêncio
    for i, w in enumerate(larguras):
        w = int(w)
        if i % 2 == 0:                                                  # posições pares = barras pretas
            retangulos.append(f'<rect x="{x}" y="0" width="{w}" height="1"/>')
        x += w
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {x + 10} 1" preserveAspectRatio="none" '
            f'shape-rendering="crispEdges" role="img" aria-label="Código de barras {html.escape(texto)}">'
            f'{"".join(retangulos)}</svg>')


def html_etiqueta(codigo_pedido: str, cabecalho: str, cliente: str, destino: str, itens: List[str], total_pecas: float,
                  codigo_barras: str) -> str:
    esc = html.escape  # dados do cliente nunca entram crus no HTML (previne XSS)
    linhas = "".join(f"<div>{esc(i)}</div>" for i in itens[:3])
    if len(itens) > 3:
        linhas += f"<div>+ {len(itens) - 3} item(ns)</div>"
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <title>Etiqueta {esc(codigo_pedido)}</title>
  <style>{ETIQUETA_CSS}</style>
</head>
<body onload="window.print()">
  <div class="box">
    <div class="header">{esc(cabecalho)}</div>
    <div class="info">
      <div class="l1"><span class="ped">{esc(codigo_pedido)}</span><span><strong>PEÇAS:</strong> {total_pecas:g}</span></div>
      <div class="cl">{esc(cliente)}</div>
      <div class="dest">{esc(destino)}</div>
      <div class="itens">{linhas}</div>
    </div>
    <div class="barcode">{code128_svg(codigo_barras)}<div class="cod">{esc(codigo_barras)}</div></div>
  </div>
</body>
</html>"""


@app.get("/api/v1/pedidos/{pedido_id}/etiqueta-html", response_class=HTMLResponse, tags=["Pedidos"])
def gerar_etiqueta(
    pedido_id: int,
    _: UserModel = Depends(exigir_perfis(UserRole.ESTOQUE, UserRole.ADMIN)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    total_pecas = sum(item.quantidade for item in pedido.itens)
    codigo_barras = f"{pedido.codigo_pedido}-V01"
    if pedido.tipo_entrega == "RETIRADA":
        cabecalho, destino = "RETIRADA NO BALCÃO", "Retirada no balcão"
    elif pedido.tipo_entrega == "TRANSPORTADORA":
        cabecalho, destino = f"TRANSPORTADORA: {pedido.transportadora or '—'}", pedido.endereco_entrega or ""
    else:
        cabecalho, destino = f"ROTA: {pedido.rota_bairro or '—'}", pedido.endereco_entrega or ""
    itens = []
    for i in pedido.itens:
        medidas = f" ({i.largura_mm:g} g)" if i.largura_mm else ""
        itens.append(f"{i.quantidade:g}x {i.produto.nome}{medidas}")
    return HTMLResponse(content=html_etiqueta(pedido.codigo_pedido, cabecalho, pedido.cliente_nome, destino, itens,
                                              total_pecas, codigo_barras))


# ==========================================
# 6. PAINEL WEB (index.html na mesma pasta)
# ==========================================
@app.get("/", include_in_schema=False)
def painel():
    return FileResponse(Path(__file__).with_name("index.html"))


# ==========================================
# 7. LISTAGENS PARA AS GUIAS + PWA
# ==========================================
@app.get("/api/v1/pedidos", response_model=List[OrderOut], tags=["Pedidos"])
def listar_pedidos(user: UserModel = Depends(usuario_atual), db: Session = Depends(get_db)):
    """Admin e estoque veem tudo; vendedor vê os seus; motorista vê os da sua rota."""
    q = db.query(OrderModel)
    if user.role == UserRole.MOTORISTA:
        q = q.filter(OrderModel.motorista_id == user.id)
    elif user.role == UserRole.VENDEDOR:
        q = q.filter(OrderModel.vendedor_id == user.id)
    return q.order_by(OrderModel.id.desc()).limit(200).all()


@app.get("/api/v1/usuarios/motoristas", tags=["Usuários"])
def listar_motoristas(_: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE, UserRole.CAIXA)), db: Session = Depends(get_db)):
    return [{"id": u.id, "nome": u.nome}
            for u in db.query(UserModel).filter(UserModel.role == UserRole.MOTORISTA)]


def _arquivo(nome: str, tipo: str):
    return FileResponse(Path(__file__).with_name(nome), media_type=tipo)


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return _arquivo("manifest.webmanifest", "application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return _arquivo("sw.js", "application/javascript")


@app.get("/icon.svg", include_in_schema=False)
def icone_svg():
    return _arquivo("icon.svg", "image/svg+xml")


@app.get("/icon-{tam}.png", include_in_schema=False)
def icone_png(tam: int):
    if tam not in (192, 512):
        raise HTTPException(status_code=404)
    return _arquivo(f"icon-{tam}.png", "image/png")


# ==========================================
# 8. CLIENTES, ESTOQUE, ORÇAMENTOS, CAIXA E COMPROVANTE
# ==========================================
@app.post("/api/v1/clientes", status_code=status.HTTP_201_CREATED, response_model=ClienteOut, tags=["Clientes"])
def cadastrar_cliente(
    dados: ClienteCreate,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    novo = CustomerModel(**dados.model_dump())
    db.add(novo)
    db.commit()
    db.refresh(novo)
    return novo


@app.get("/api/v1/clientes", response_model=List[ClienteOut], tags=["Clientes"])
def listar_clientes(
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.GARCOM, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    return db.query(CustomerModel).order_by(CustomerModel.nome).limit(1000).all()


@app.post("/api/v1/produtos/{produto_id}/entrada", tags=["Produtos"])
def entrada_estoque(
    produto_id: int,
    dados: EntradaEstoque,
    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE)),
    db: Session = Depends(get_db),
):
    prod = db.get(ProductModel, produto_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Produto não encontrado.")
    if dados.custo_unitario is not None:   # custo médio ponderado
        atual = max(prod.quantidade_atual or 0.0, 0.0)
        prod.preco_custo = round((atual * (prod.preco_custo or 0.0) + dados.quantidade * dados.custo_unitario)
                                 / (atual + dados.quantidade), 4)
    prod.quantidade_atual += dados.quantidade
    partes = [p for p in (f"Fornecedor: {dados.fornecedor}" if dados.fornecedor else "",
                          f"Doc: {dados.documento}" if dados.documento else "") if p]
    registrar_mov(db, prod, "ENTRADA", dados.quantidade, " · ".join(partes) or "Entrada de estoque", user)
    db.commit()
    return {"mensagem": "Entrada registrada.", "quantidade_atual": prod.quantidade_atual, "preco_custo": prod.preco_custo}


@app.post("/api/v1/pedidos/{pedido_id}/aprovar", tags=["Pedidos"])
def aprovar_orcamento(
    pedido_id: int,
    dados: PagamentoRequest,
    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.status != OrderStatus.ORCAMENTO:
        raise HTTPException(status_code=409, detail="Este pedido não é um orçamento.")
    total = pedido.total or 0.0
    troco = validar_pagamento(dados.forma_pagamento, dados.valor_recebido, total)
    if (dados.forma_pagamento != "A_PRAZO" and cfg_get(db, "exigir_caixa", "0") == "1"
            and not _caixa_aberto(db, user.id)):
        raise HTTPException(status_code=409, detail="Abra o caixa antes de cobrar (aba Caixa).")
    for item in pedido.itens:
        prod = (db.query(ProductModel).filter(ProductModel.id == item.produto_id)
                .with_for_update().first())
        if prod.tipo == "SERVICO":
            continue
        if (prod.quantidade_atual - prod.quantidade_reservada) + 1e-9 < item.consumo:
            raise HTTPException(status_code=400, detail=f"Estoque insuficiente para {prod.nome}.")
        prod.quantidade_reservada += item.consumo
    pedido.forma_pagamento = dados.forma_pagamento
    pedido.valor_recebido = dados.valor_recebido
    pedido.pago = dados.forma_pagamento != "A_PRAZO"
    if dados.forma_pagamento == "A_PRAZO":
        pedido.vencimento = dados.vencimento or (
            datetime.now() + timedelta(days=int(cfg_num(db, "prazo_padrao_dias", 30)))).date().isoformat()
    else:
        registrar_pagamento(db, pedido, total, dados.forma_pagamento, user)
    pedido.status = OrderStatus.PENDENTE_SEPARACAO
    db.commit()
    return {"mensagem": "Orçamento aprovado.", "troco": troco}


@app.post("/api/v1/pedidos/{pedido_id}/cancelar", tags=["Pedidos"])
def cancelar_orcamento(
    pedido_id: int,
    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.status != OrderStatus.ORCAMENTO:
        raise HTTPException(status_code=409, detail="Só orçamentos podem ser cancelados.")
    auditar(db, user, "ORCAMENTO_CANCELADO", f"{pedido.codigo_pedido} – {pedido.cliente_nome} – {pedido.total or 0:.2f}")
    db.delete(pedido)
    db.commit()
    return {"mensagem": "Orçamento cancelado."}


class LocalizacaoEntregaIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


@app.patch("/api/v1/pedidos/{pedido_id}/localizacao", tags=["Pedidos"])
def definir_localizacao_entrega(pedido_id: int, dados: LocalizacaoEntregaIn,
                                _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE, UserRole.CAIXA)),
                                db: Session = Depends(get_db)):
    pedido = db.get(OrderModel, pedido_id)
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido não encontrado.")
    if pedido.tipo_entrega != "ENTREGA":
        raise HTTPException(status_code=400, detail="Só pedidos de delivery possuem ponto de entrega.")
    pedido.latitude_entrega = dados.latitude
    pedido.longitude_entrega = dados.longitude
    db.commit()
    return {"ok": True, "pedido_id": pedido.id, "latitude": pedido.latitude_entrega, "longitude": pedido.longitude_entrega}


@app.post("/api/v1/pedidos/{pedido_id}/retirar", tags=["Pedidos"])
def entregar_retirada(
    pedido_id: int,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.ESTOQUE, UserRole.GARCOM, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.tipo_entrega != "RETIRADA" or pedido.status != OrderStatus.SEPARADO_E_ETIQUETADO:
        raise HTTPException(status_code=409, detail="Só pedidos de retirada já separados podem ser entregues no balcão.")
    pedido.status = OrderStatus.CONCLUIDO
    db.commit()
    return {"mensagem": "Pedido entregue ao cliente."}


@app.get("/api/v1/relatorios/dashboard", tags=["Relatórios"])
def dashboard_gerencial(
    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    """Indicadores agregados dos últimos sete dias para o painel inicial."""
    hoje_local = datetime.now().astimezone().date()
    inicio_data = hoje_local - timedelta(days=6)
    inicio = datetime.combine(inicio_data, datetime.min.time()).astimezone().astimezone(timezone.utc)
    consulta = db.query(OrderModel).filter(
        OrderModel.criado_em >= inicio,
        OrderModel.status != OrderStatus.ORCAMENTO,
    )
    if user.role == UserRole.VENDEDOR:
        consulta = consulta.filter(OrderModel.vendedor_id == user.id)
    pedidos = consulta.all()
    dias = {}
    for i in range(7):
        d = inicio_data + timedelta(days=i)
        dias[d.isoformat()] = {"dia": d.strftime("%d/%m"), "vendas": 0, "pedidos": 0}
    produtos = {}
    for pedido in pedidos:
        dt = _utc(pedido.criado_em).astimezone().date().isoformat()
        if dt in dias:
            dias[dt]["vendas"] += float(pedido.total or 0)
            dias[dt]["pedidos"] += 1
        for item in pedido.itens:
            nome_produto = item.produto.nome if item.produto else f"Produto {item.produto_id}"
            produtos[nome_produto] = produtos.get(nome_produto, 0) + int(item.quantidade or 0)
    ranking = sorted(
        [{"nome": nome, "quantidade": qtd} for nome, qtd in produtos.items()],
        key=lambda x: x["quantidade"], reverse=True
    )[:5]
    return {
        "periodo": "7 dias",
        "dias": list(dias.values()),
        "total_periodo": round(sum(x["vendas"] for x in dias.values()), 2),
        "pedidos_periodo": sum(x["pedidos"] for x in dias.values()),
        "produtos_mais_vendidos": ranking,
    }


@app.get("/api/v1/relatorios/resumo", tags=["Relatórios"])
def resumo_do_dia(
    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    inicio = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    q = db.query(OrderModel).filter(OrderModel.criado_em >= inicio, OrderModel.status != OrderStatus.ORCAMENTO)
    abertos = db.query(OrderModel).filter(OrderModel.status == OrderStatus.ORCAMENTO)
    if user.role == UserRole.VENDEDOR:
        q = q.filter(OrderModel.vendedor_id == user.id)
        abertos = abertos.filter(OrderModel.vendedor_id == user.id)
    pedidos = q.all()
    por_forma: dict = {}
    for p in pedidos:
        chave = p.forma_pagamento or "—"
        por_forma[chave] = round(por_forma.get(chave, 0.0) + (p.total or 0.0), 2)
    total = round(sum(p.total or 0.0 for p in pedidos), 2)
    baixo = [
        {"nome": p.nome, "disponivel": round(p.quantidade_atual - p.quantidade_reservada, 3),
         "minimo": p.estoque_minimo}
        for p in db.query(ProductModel).all()
        if p.tipo != "SERVICO" and (p.estoque_minimo or 0) > 0
        and (p.quantidade_atual - p.quantidade_reservada) <= p.estoque_minimo
    ]
    return {"vendas": len(pedidos), "total": total,
            "ticket_medio": round(total / len(pedidos), 2) if pedidos else 0.0,
            "por_forma": por_forma, "orcamentos_abertos": abertos.count(), "estoque_baixo": baixo,
            "a_receber": round(sum(x["saldo"] for x in _a_receber(db, user)), 2),
            "vencido": round(sum(x["saldo"] for x in _a_receber(db, user) if x["vencido"]), 2)}


COMPROVANTE_CSS = """
@page { size: 80mm auto; margin: 0; }
body { font-family: "Courier New", monospace; font-size: 12px; width: 72mm; margin: 4px; }
h1 { font-size: 15px; text-align: center; margin: 0; }
.c { text-align: center; } hr { border: 0; border-top: 1px dashed #000; }
table { width: 100%; border-collapse: collapse; } td.d { text-align: right; white-space: nowrap; }
.t { font-size: 14px; font-weight: bold; }
"""


def brl(v) -> str:
    return f"R$ {(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@app.get("/api/v1/pedidos/{pedido_id}/comprovante-html", response_class=HTMLResponse, tags=["Pedidos"])
def comprovante(
    pedido_id: int,
    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.ESTOQUE, UserRole.FINANCEIRO, UserRole.GARCOM, UserRole.CAIXA)),
    db: Session = Depends(get_db),
):
    p = buscar_pedido(db, pedido_id)
    esc = html.escape
    linhas = ""
    for i in p.itens:
        medidas = ""
        if i.largura_mm:
            medidas = f" ({i.largura_mm:g} g)"
        linhas += f"<tr><td>{i.quantidade}x {esc(i.produto.nome)}{esc(medidas)}</td><td class='d'>{brl(i.subtotal)}</td></tr>"
    titulo = "ORÇAMENTO" if p.status == OrderStatus.ORCAMENTO else "COMPROVANTE DE VENDA"
    forma = (p.forma_pagamento or "—").replace("_", " ").title()
    if p.tipo_entrega == "RETIRADA":
        destino = "Retirada no balcão"
    elif p.tipo_entrega == "TRANSPORTADORA":
        destino = esc(f"Transportadora: {p.transportadora or '—'}" + (f" · {p.endereco_entrega}" if p.endereco_entrega else ""))
    else:
        destino = esc(p.endereco_entrega) + (f" (Rota {esc(p.rota_bairro)})" if p.rota_bairro else "")
    cfg = config_todas(db)
    nome_emp = esc(cfg["empresa_nome"] or EMPRESA_NOME or "CONNECTFOOD")
    cab = "".join(f"<div class='c'>{esc(t)}</div>" for t in (
        f"CNPJ: {cfg['empresa_cnpj']}" if cfg["empresa_cnpj"] else "", cfg["empresa_telefone"], cfg["empresa_endereco"]) if t)
    extra = ""
    if p.status == OrderStatus.ORCAMENTO and cfg["validade_orcamento_dias"] > 0:
        validade = (_utc(p.criado_em) + timedelta(days=int(cfg["validade_orcamento_dias"]))).astimezone()
        extra += f"<div>Válido até: {validade:%d/%m/%Y}</div>"
    saldo = 0.0 if p.pago else max((p.total or 0.0) - p.valor_pago, 0.0)
    if p.status != OrderStatus.ORCAMENTO and saldo > 0.005:
        venc = p.vencimento.split("-")[::-1] if p.vencimento else []
        extra += f"<tr><td>A receber</td><td class='d'>{brl(saldo)}</td></tr>" + (
            f"<tr><td>Vencimento</td><td class='d'>{'/'.join(venc)}</td></tr>" if venc else "")
    rodape = esc(cfg["rodape_comprovante"]) or "Documento sem valor fiscal."
    pagina = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8"><title>{esc(p.codigo_pedido)}</title>
<style>{COMPROVANTE_CSS}</style></head><body onload="window.print()">
<h1>{nome_emp}</h1>{cab}<div class="c">{titulo}</div><hr>
<div>Pedido: {esc(p.codigo_pedido)}</div><div>Data: {p.criado_em:%d/%m/%Y %H:%M}</div>{extra if p.status == OrderStatus.ORCAMENTO else ""}
<div>Cliente: {esc(p.cliente_nome)}</div><div>Destino: {destino}</div><hr>
<table>{linhas}</table><hr>
<table><tr><td>Desconto</td><td class="d">{brl(p.desconto)}</td></tr>
<tr class="t"><td>TOTAL</td><td class="d">{brl(p.total)}</td></tr>
<tr><td>Pagamento</td><td class="d">{esc(forma)}</td></tr>{extra if p.status != OrderStatus.ORCAMENTO else ""}</table><hr>
<div class="c">{rodape}</div></body></html>"""
    return HTMLResponse(content=pagina)


# ==========================================
# 9. SAÚDE E SUPORTE (usados pelo ConnectFood Central)
# ==========================================
@app.get("/ir", include_in_schema=False)
@app.get("/ir/{ident}", include_in_schema=False)
def ir_servidor(ident: str = ""):
    """O link /ir/<empresa> também funciona no endereço de um servidor: encaminha ao Central, que direciona à empresa.
    Sem CENTRAL_URL configurado, abre o próprio sistema."""
    if CENTRAL_URL and ident:
        return RedirectResponse(f"{CENTRAL_URL}/ir/{quote(ident, safe='')}", status_code=307)
    return RedirectResponse("/", status_code=307)


@app.get("/saude", include_in_schema=False)
def saude(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Banco de dados indisponível.")
    return {"status": "ok", "versao": VERSAO, "empresa": EMPRESA_NOME, "suspenso": assinatura_suspensa(db)}


def exigir_suporte(x_suporte_token: Optional[str] = Header(None)) -> None:
    """Acesso do suporte: só funciona se a instância tiver SUPORTE_TOKEN definido (segredo único por empresa)."""
    esperado = os.getenv("SUPORTE_TOKEN")
    if not esperado:
        raise HTTPException(status_code=404)
    if not x_suporte_token or not hmac.compare_digest(x_suporte_token.encode(), esperado.encode()):
        raise HTTPException(status_code=403, detail="Token de suporte inválido.")


class SuspensaoRequest(BaseModel):
    suspenso: bool


class ResetAdminRequest(BaseModel):
    usuario: Optional[str] = Field(None, min_length=3, max_length=30, pattern=r"^[A-Za-z0-9._-]+$")
    nova_senha: str = Field(min_length=6, max_length=128)


@app.get("/api/v1/suporte/resumo", include_in_schema=False)
def suporte_resumo(_: None = Depends(exigir_suporte), db: Session = Depends(get_db)):
    ultimo = db.query(OrderModel).order_by(OrderModel.id.desc()).first()
    return {"versao": VERSAO, "empresa": EMPRESA_NOME, "suspenso": assinatura_suspensa(db),
            "usuarios": db.query(UserModel).count(), "produtos": db.query(ProductModel).count(),
            "clientes": db.query(CustomerModel).count(), "pedidos": db.query(OrderModel).count(),
            "ultimo_pedido": ultimo.criado_em.isoformat() if ultimo and ultimo.criado_em else None,
            "banco_mb": round(DB_PATH.stat().st_size / 1_048_576, 2)}


@app.post("/api/v1/suporte/suspender", include_in_schema=False)
def suporte_suspender(dados: SuspensaoRequest, _: None = Depends(exigir_suporte), db: Session = Depends(get_db)):
    c = db.get(ConfigModel, "suspenso") or ConfigModel(chave="suspenso")
    c.valor = "1" if dados.suspenso else "0"
    db.add(c)
    db.commit()
    return {"suspenso": dados.suspenso}


@app.post("/api/v1/suporte/resetar-admin", include_in_schema=False)
def suporte_resetar_admin(dados: ResetAdminRequest, _: None = Depends(exigir_suporte), db: Session = Depends(get_db)):
    q = db.query(UserModel)
    adm = (q.filter(UserModel.usuario == dados.usuario.lower()).first() if dados.usuario
           else q.filter(UserModel.role == UserRole.ADMIN).order_by(UserModel.id).first())
    if adm and adm.role != UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="O usuário informado não é administrador.")
    if not adm:
        if not dados.usuario:
            raise HTTPException(status_code=400, detail="Não há administrador; informe o usuário a criar.")
        adm = UserModel(nome="Administrador", usuario=dados.usuario.lower(), role=UserRole.ADMIN,
                        senha_hash=hash_password(dados.nova_senha))
        db.add(adm)
    else:
        adm.senha_hash = hash_password(dados.nova_senha)
    db.commit()
    return {"usuario": adm.usuario}


@app.get("/api/v1/suporte/backup", include_in_schema=False)
def suporte_backup(_: None = Depends(exigir_suporte)):
    """Cópia consistente do banco (segura mesmo com o sistema em uso)."""
    destino = Path(tempfile.gettempdir()) / f"cg-backup-{uuid.uuid4().hex}.db"
    origem, copia = sqlite3.connect(DB_PATH), sqlite3.connect(destino)
    try:
        origem.backup(copia)
    finally:
        copia.close()
        origem.close()
    return FileResponse(destino, media_type="application/octet-stream", filename="backup.db",
                        background=BackgroundTask(destino.unlink, missing_ok=True))


# ==========================================
# 10. USUÁRIOS (gestão), CONFIGURAÇÕES E RASTREIO DA FROTA
# ==========================================
class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    usuario: str
    role: UserRole
    ativo: Optional[bool] = True
    trocar_senha: Optional[bool] = False


class UsuarioPatch(BaseModel):
    nome: Optional[str] = Field(None, min_length=2, max_length=120)
    role: Optional[UserRole] = None
    ativo: Optional[bool] = None


class TrocarSenhaRequest(BaseModel):
    senha_atual: str
    nova_senha: str = Field(min_length=6, max_length=128)


def config_ativa(db: Session, chave: str) -> bool:
    c = db.get(ConfigModel, chave)
    return bool(c and c.valor == "1")


def _admins_ativos(db: Session) -> int:
    return db.query(UserModel).filter(UserModel.role == UserRole.ADMIN, UserModel.ativo == True).count()  # noqa: E712


@app.get("/api/v1/usuarios", response_model=List[UsuarioOut], tags=["Usuários"])
def listar_usuarios(_: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    return db.query(UserModel).order_by(UserModel.nome).all()


@app.patch("/api/v1/usuarios/{usuario_id}", response_model=UsuarioOut, tags=["Usuários"])
def alterar_usuario(usuario_id: int, dados: UsuarioPatch,
                    atual: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    u = db.get(UserModel, usuario_id)
    if not u:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    perde_admin = dados.ativo is False or (dados.role is not None and dados.role != UserRole.ADMIN)
    if u.id == atual.id and perde_admin:
        raise HTTPException(status_code=400, detail="Você não pode desativar nem rebaixar o seu próprio acesso.")
    if u.role == UserRole.ADMIN and u.ativo is not False and perde_admin and _admins_ativos(db) <= 1:
        raise HTTPException(status_code=400, detail="É preciso manter pelo menos um administrador ativo.")
    if dados.nome:
        u.nome = dados.nome
    if dados.role is not None:
        u.role = dados.role
    if dados.ativo is not None:
        u.ativo = dados.ativo
    auditar(db, atual, "USUARIO_ALTERADO", f"{u.usuario}: nome={dados.nome} perfil={dados.role} ativo={dados.ativo}")
    db.commit()
    return u


@app.post("/api/v1/usuarios/{usuario_id}/redefinir-senha", tags=["Usuários"])
def redefinir_senha(usuario_id: int, adm: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
                    db: Session = Depends(get_db)):
    u = db.get(UserModel, usuario_id)
    if not u:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    temporaria = secrets.token_urlsafe(6)
    u.senha_hash = hash_password(temporaria)
    u.trocar_senha = True
    auditar(db, adm, "SENHA_REDEFINIDA", u.usuario)
    db.commit()
    return {"usuario": u.usuario, "senha_temporaria": temporaria}


@app.post("/api/v1/auth/trocar-senha", tags=["Usuários"])
def trocar_senha(dados: TrocarSenhaRequest, user: UserModel = Depends(usuario_atual), db: Session = Depends(get_db)):
    if not verify_password(dados.senha_atual, user.senha_hash):
        raise HTTPException(status_code=400, detail="Senha atual incorreta.")
    if dados.nova_senha == dados.senha_atual:
        raise HTTPException(status_code=400, detail="A nova senha precisa ser diferente da atual.")
    user.senha_hash = hash_password(dados.nova_senha)
    user.trocar_senha = False
    db.commit()
    return {"mensagem": "Senha alterada."}


CONFIG_PADRAO = {"vendedor_separa": "0", "exigir_caixa": "0", "desconto_max_vendedor": "100", "prazo_padrao_dias": "30",
                 "validade_orcamento_dias": "15", "limite_velocidade": str(VELOCIDADE_LIMITE_KMH),
                 "empresa_nome": "", "empresa_cnpj": "", "empresa_telefone": "", "empresa_endereco": "",
                 "rodape_comprovante": ""}
CONFIG_BOOL = {"vendedor_separa", "exigir_caixa"}
CONFIG_NUM = {"desconto_max_vendedor": (0, 100), "prazo_padrao_dias": (0, 365),
              "validade_orcamento_dias": (0, 365), "limite_velocidade": (20, 200)}


def config_todas(db: Session) -> dict:
    out: dict = {}
    for k, pad in CONFIG_PADRAO.items():
        v = cfg_get(db, k, pad)
        if k in CONFIG_BOOL:
            out[k] = v == "1"
        elif k in CONFIG_NUM:
            try:
                out[k] = float(v)
            except (TypeError, ValueError):
                out[k] = float(pad)
        else:
            out[k] = v or ""
    return out


@app.get("/api/v1/configuracoes", tags=["Configurações"])
def ler_configuracoes(_: UserModel = Depends(usuario_atual), db: Session = Depends(get_db)):
    return config_todas(db)


@app.put("/api/v1/configuracoes", tags=["Configurações"])
def salvar_configuracoes(dados: Dict[str, Any] = Body(...), admin: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
                         db: Session = Depends(get_db)):
    """Aceita apenas as opções conhecidas; pode enviar só as que mudaram."""
    alterados = []
    for k, v in dados.items():
        if k not in CONFIG_PADRAO:
            raise HTTPException(status_code=400, detail=f"Opção desconhecida: {k}")
        if k in CONFIG_BOOL:
            valor = "1" if v in (True, 1, "1", "true", "on") else "0"
        elif k in CONFIG_NUM:
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail=f"Valor inválido para {k}.")
            lo, hi = CONFIG_NUM[k]
            if not lo <= n <= hi:
                raise HTTPException(status_code=400, detail=f"{k} deve estar entre {lo} e {hi}.")
            valor = f"{n:g}"
        else:
            valor = str(v or "").strip()
            if len(valor) > 200:
                raise HTTPException(status_code=400, detail=f"{k}: máximo de 200 caracteres.")
        c = db.get(ConfigModel, k) or ConfigModel(chave=k)
        c.valor = valor
        db.add(c)
        alterados.append(k)
    auditar(db, admin, "CONFIG_ALTERADA", ", ".join(alterados))
    db.commit()
    return config_todas(db)


def _online(dt) -> bool:
    dt = _utc(dt)
    return bool(dt and (agora() - dt).total_seconds() < 90)


@app.get("/api/v1/rastreio/frota", tags=["Rastreio"])
def rastreio_frota(_: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE, UserRole.CAIXA)),
                   db: Session = Depends(get_db)):
    """Última posição, velocidade e situação de cada caminhão."""
    inicio_dia = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    limite_vel = cfg_num(db, "limite_velocidade", VELOCIDADE_LIMITE_KMH)
    saida = []
    for b in db.query(ComputadorBordoModel).all():
        m = db.get(UserModel, b.motorista_id)
        if not m or m.ativo is False:
            continue
        pedido = db.get(OrderModel, b.pedido_ativo_id) if b.pedido_ativo_id else None
        saida.append({
            "motorista_id": m.id, "nome": m.nome,
            "latitude": b.ultima_latitude, "longitude": b.ultima_longitude,
            "velocidade": b.velocidade_atual or 0.0, "velocidade_maxima": b.velocidade_maxima_jornada or 0.0,
            "bateria": b.bateria, "online": _online(b.atualizado_em),
            "atualizado_em": _utc(b.atualizado_em).isoformat() if b.atualizado_em else None,
            "entregas_em_rota": db.query(OrderModel).filter(
                OrderModel.motorista_id == m.id, OrderModel.status == OrderStatus.EM_ROTA).count(),
            "pedido_ativo": pedido.codigo_pedido if pedido else None,
            "destino": pedido.endereco_entrega if pedido else None,
            "excessos_hoje": db.query(TelemetriaModel).filter(
                TelemetriaModel.motorista_id == m.id, TelemetriaModel.criado_em >= inicio_dia,
                TelemetriaModel.velocidade > limite_vel).count(),
        })
    return saida


@app.get("/api/v1/rastreio/{motorista_id}/trilha", tags=["Rastreio"])
def rastreio_trilha(motorista_id: int, horas: int = Query(8, ge=1, le=72),
                    _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE, UserRole.CAIXA)),
                    db: Session = Depends(get_db)):
    pts = (db.query(TelemetriaModel)
           .filter(TelemetriaModel.motorista_id == motorista_id,
                   TelemetriaModel.criado_em >= agora() - timedelta(hours=horas))
           .order_by(TelemetriaModel.criado_em).limit(3000).all())
    return [[p.latitude, p.longitude, round(p.velocidade or 0, 1), _utc(p.criado_em).isoformat()] for p in pts]


# ==========================================
# 12. FINANCEIRO, CAIXA, ESTOQUE, RELATÓRIOS, AUDITORIA E BACKUP
# ==========================================
class AjusteEstoque(BaseModel):
    tipo: Literal["AJUSTE", "PERDA"] = "AJUSTE"
    quantidade: float = Field(ge=0)
    motivo: str = Field(min_length=3, max_length=200)


class ReceberRequest(BaseModel):
    valor: float = Field(gt=0)
    forma: Literal["DINHEIRO", "PIX", "CARTAO_DEBITO", "CARTAO_CREDITO"]


class AbrirCaixaRequest(BaseModel):
    valor_abertura: float = Field(0, ge=0)


class MovCaixaRequest(BaseModel):
    tipo: Literal["SANGRIA", "SUPRIMENTO"]
    valor: float = Field(gt=0)
    motivo: str = Field(min_length=3, max_length=200)


class FecharCaixaRequest(BaseModel):
    valor_contado: float = Field(ge=0)
    observacao: Optional[str] = Field(None, max_length=300)


# ---- estoque: ajuste, perda e movimentações ----
@app.post("/api/v1/produtos/{produto_id}/ajuste", tags=["Produtos"])
def ajustar_estoque(produto_id: int, dados: AjusteEstoque,
                    user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE)),
                    db: Session = Depends(get_db)):
    """AJUSTE: informa a contagem física (vira o novo saldo). PERDA: subtrai a quantidade perdida/quebrada."""
    prod = db.get(ProductModel, produto_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Produto não encontrado.")
    antes = prod.quantidade_atual or 0.0
    if dados.tipo == "AJUSTE":
        if dados.quantidade + 1e-9 < (prod.quantidade_reservada or 0.0):
            raise HTTPException(status_code=400, detail="A contagem é menor que a quantidade já reservada para pedidos.")
        diferenca = dados.quantidade - antes
        prod.quantidade_atual = dados.quantidade
    else:
        if dados.quantidade > antes - (prod.quantidade_reservada or 0.0) + 1e-9:
            raise HTTPException(status_code=400, detail="A perda é maior que o estoque disponível.")
        diferenca = -dados.quantidade
        prod.quantidade_atual = antes - dados.quantidade
    registrar_mov(db, prod, dados.tipo, diferenca, dados.motivo, user)
    auditar(db, user, "ESTOQUE_" + dados.tipo, f"{prod.nome}: {antes:g} -> {prod.quantidade_atual:g} ({dados.motivo})")
    db.commit()
    return {"mensagem": "Estoque atualizado.", "quantidade_atual": prod.quantidade_atual}


@app.get("/api/v1/produtos/{produto_id}/movimentos", tags=["Produtos"])
def movimentos_estoque(produto_id: int, _: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.ESTOQUE)),
                       db: Session = Depends(get_db)):
    nomes = {u.id: u.nome for u in db.query(UserModel).all()}
    movs = (db.query(MovEstoqueModel).filter(MovEstoqueModel.produto_id == produto_id)
            .order_by(MovEstoqueModel.id.desc()).limit(100).all())
    return [{"data": _utc(m.criado_em).isoformat(), "tipo": m.tipo, "quantidade": m.quantidade,
             "saldo_apos": m.saldo_apos, "motivo": m.motivo, "usuario": nomes.get(m.usuario_id, "")} for m in movs]


# ---- contas a receber ----
def _a_receber(db: Session, user: UserModel) -> list:
    q = db.query(OrderModel).filter(OrderModel.status != OrderStatus.ORCAMENTO, OrderModel.pago.is_not(True))
    if user.role == UserRole.VENDEDOR:
        q = q.filter(OrderModel.vendedor_id == user.id)
    hoje = datetime.now().astimezone().date().isoformat()
    lista = []
    for p in q.order_by(OrderModel.id.desc()).all():
        saldo = round((p.total or 0.0) - p.valor_pago, 2)
        if saldo > 0.005:
            lista.append({"id": p.id, "codigo_pedido": p.codigo_pedido, "cliente_nome": p.cliente_nome,
                          "total": p.total or 0.0, "pago": p.valor_pago, "saldo": saldo, "vencimento": p.vencimento,
                          "vencido": bool(p.vencimento and p.vencimento < hoje)})
    lista.sort(key=lambda x: (not x["vencido"], x["vencimento"] or "9999"))
    return lista


@app.get("/api/v1/financeiro/a-receber", tags=["Financeiro"])
def listar_a_receber(user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
                     db: Session = Depends(get_db)):
    return _a_receber(db, user)


@app.post("/api/v1/pedidos/{pedido_id}/receber", tags=["Financeiro"])
def receber_pagamento(pedido_id: int, dados: ReceberRequest,
                      user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
                      db: Session = Depends(get_db)):
    pedido = buscar_pedido(db, pedido_id)
    if pedido.status == OrderStatus.ORCAMENTO:
        raise HTTPException(status_code=409, detail="Orçamento ainda não foi aprovado.")
    saldo = round((pedido.total or 0.0) - pedido.valor_pago, 2)
    if pedido.pago or saldo <= 0.005:
        raise HTTPException(status_code=409, detail="Este pedido já está quitado.")
    if dados.valor > saldo + 0.005:
        raise HTTPException(status_code=400, detail=f"O valor é maior que o saldo ({saldo:.2f}).")
    if dados.forma == "DINHEIRO" and cfg_get(db, "exigir_caixa", "0") == "1" and not _caixa_aberto(db, user.id):
        raise HTTPException(status_code=409, detail="Abra o caixa antes de receber em dinheiro.")
    registrar_pagamento(db, pedido, dados.valor, dados.forma, user)
    db.flush()
    db.refresh(pedido)
    restante = round((pedido.total or 0.0) - pedido.valor_pago, 2)
    pedido.pago = restante <= 0.005
    auditar(db, user, "RECEBIMENTO", f"{pedido.codigo_pedido}: {dados.valor:.2f} ({dados.forma}); saldo {max(restante, 0):.2f}")
    db.commit()
    return {"mensagem": "Recebimento registrado.", "saldo": max(restante, 0.0), "quitado": pedido.pago}


# ---- caixa ----
def _caixa_aberto(db: Session, user_id: int):
    return db.query(CaixaModel).filter(CaixaModel.operador_id == user_id, CaixaModel.status == "ABERTO").first()


def _resumo_caixa(db: Session, cx: CaixaModel) -> dict:
    q = db.query(PagamentoModel).filter(PagamentoModel.usuario_id == cx.operador_id,
                                        PagamentoModel.criado_em >= _utc(cx.aberto_em))
    if cx.fechado_em:
        q = q.filter(PagamentoModel.criado_em <= _utc(cx.fechado_em))
    por_forma: dict = {}
    for p in q.all():
        por_forma[p.forma] = round(por_forma.get(p.forma, 0.0) + p.valor, 2)
    movs = db.query(MovCaixaModel).filter(MovCaixaModel.caixa_id == cx.id).order_by(MovCaixaModel.id).all()
    sangrias = round(sum(m.valor for m in movs if m.tipo == "SANGRIA"), 2)
    suprimentos = round(sum(m.valor for m in movs if m.tipo == "SUPRIMENTO"), 2)
    esperado = round((cx.valor_abertura or 0.0) + por_forma.get("DINHEIRO", 0.0) + suprimentos - sangrias, 2)
    return {"id": cx.id, "status": cx.status, "aberto_em": _utc(cx.aberto_em).isoformat(),
            "fechado_em": _utc(cx.fechado_em).isoformat() if cx.fechado_em else None,
            "valor_abertura": cx.valor_abertura or 0.0, "por_forma": por_forma, "sangrias": sangrias,
            "suprimentos": suprimentos, "esperado_dinheiro": esperado, "valor_contado": cx.valor_contado,
            "diferenca": round(cx.valor_contado - esperado, 2) if cx.valor_contado is not None else None,
            "movimentos": [{"tipo": m.tipo, "valor": m.valor, "motivo": m.motivo, "data": _utc(m.criado_em).isoformat()} for m in movs]}


@app.get("/api/v1/caixa/atual", tags=["Caixa"])
def caixa_atual(user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)), db: Session = Depends(get_db)):
    cx = _caixa_aberto(db, user.id)
    return _resumo_caixa(db, cx) if cx else None


@app.post("/api/v1/caixa/abrir", tags=["Caixa"])
def abrir_caixa(dados: AbrirCaixaRequest, user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
                db: Session = Depends(get_db)):
    if _caixa_aberto(db, user.id):
        raise HTTPException(status_code=409, detail="Você já tem um caixa aberto.")
    cx = CaixaModel(operador_id=user.id, valor_abertura=dados.valor_abertura, status="ABERTO")
    db.add(cx)
    auditar(db, user, "CAIXA_ABERTO", f"abertura {dados.valor_abertura:.2f}")
    db.commit()
    return _resumo_caixa(db, cx)


@app.post("/api/v1/caixa/movimento", tags=["Caixa"])
def movimento_caixa(dados: MovCaixaRequest, user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
                    db: Session = Depends(get_db)):
    cx = _caixa_aberto(db, user.id)
    if not cx:
        raise HTTPException(status_code=409, detail="Abra o caixa primeiro.")
    if dados.tipo == "SANGRIA" and dados.valor > _resumo_caixa(db, cx)["esperado_dinheiro"] + 0.005:
        raise HTTPException(status_code=400, detail="A sangria é maior que o dinheiro disponível no caixa.")
    db.add(MovCaixaModel(caixa_id=cx.id, tipo=dados.tipo, valor=dados.valor, motivo=dados.motivo))
    auditar(db, user, "CAIXA_" + dados.tipo, f"{dados.valor:.2f} – {dados.motivo}")
    db.commit()
    return _resumo_caixa(db, cx)


@app.post("/api/v1/caixa/fechar", tags=["Caixa"])
def fechar_caixa(dados: FecharCaixaRequest, user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO, UserRole.CAIXA)),
                 db: Session = Depends(get_db)):
    cx = _caixa_aberto(db, user.id)
    if not cx:
        raise HTTPException(status_code=409, detail="Não há caixa aberto.")
    esperado = _resumo_caixa(db, cx)["esperado_dinheiro"]
    cx.fechado_em, cx.status = agora(), "FECHADO"
    cx.valor_esperado, cx.valor_contado, cx.observacao = esperado, dados.valor_contado, dados.observacao
    auditar(db, user, "CAIXA_FECHADO", f"esperado {esperado:.2f}, contado {dados.valor_contado:.2f}")
    db.commit()
    return _resumo_caixa(db, cx)


# ---- relatórios ----
def _periodo(inicio: Optional[str], fim: Optional[str]):
    hoje = datetime.now().astimezone().date()
    try:
        di = date.fromisoformat(inicio) if inicio else hoje.replace(day=1)
        df = date.fromisoformat(fim) if fim else hoje
    except ValueError:
        raise HTTPException(status_code=400, detail="Use datas no formato AAAA-MM-DD.")
    if df < di or (df - di).days > 366:
        raise HTTPException(status_code=400, detail="Período inválido (máximo de 1 ano).")
    ini = datetime(di.year, di.month, di.day).astimezone(timezone.utc)
    fim_ = (datetime(df.year, df.month, df.day) + timedelta(days=1)).astimezone(timezone.utc)
    return di, df, ini, fim_


def _pedidos_periodo(db: Session, user: UserModel, ini, fim_):
    q = db.query(OrderModel).filter(OrderModel.criado_em >= ini, OrderModel.criado_em < fim_,
                                    OrderModel.status != OrderStatus.ORCAMENTO)
    if user.role == UserRole.VENDEDOR:
        q = q.filter(OrderModel.vendedor_id == user.id)
    return q.order_by(OrderModel.id).all()


@app.get("/api/v1/relatorios/vendas", tags=["Relatórios"])
def relatorio_vendas(inicio: Optional[str] = Query(None), fim: Optional[str] = Query(None),
                     user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO)),
                     db: Session = Depends(get_db)):
    di, df, ini, fim_ = _periodo(inicio, fim)
    pedidos = _pedidos_periodo(db, user, ini, fim_)
    nomes = {u.id: u.nome for u in db.query(UserModel).all()}
    por_dia: dict = {}
    por_forma: dict = {}
    por_vend: dict = {}
    produtos: dict = {}
    total = desconto = receita_c = custo = 0.0
    for p in pedidos:
        t = p.total or 0.0
        total += t
        desconto += p.desconto or 0.0
        dia = _utc(p.criado_em).astimezone().date().isoformat()
        d = por_dia.setdefault(dia, {"dia": dia, "total": 0.0, "qtd": 0})
        d["total"], d["qtd"] = round(d["total"] + t, 2), d["qtd"] + 1
        f = p.forma_pagamento or "—"
        por_forma[f] = round(por_forma.get(f, 0.0) + t, 2)
        nv = nomes.get(p.vendedor_id, "?")
        v = por_vend.setdefault(nv, {"nome": nv, "total": 0.0, "qtd": 0})
        v["total"], v["qtd"] = round(v["total"] + t, 2), v["qtd"] + 1
        for i in p.itens:
            r = produtos.setdefault(i.produto.nome, {"nome": i.produto.nome, "pecas": 0, "faturamento": 0.0})
            r["pecas"] += i.quantidade
            r["faturamento"] = round(r["faturamento"] + (i.subtotal or 0.0), 2)
            if i.custo_unitario and i.consumo is not None:
                receita_c += i.subtotal or 0.0
                custo += i.consumo * i.custo_unitario
    margem = round(receita_c - custo, 2)
    return {"inicio": di.isoformat(), "fim": df.isoformat(), "vendas": len(pedidos), "total": round(total, 2),
            "ticket_medio": round(total / len(pedidos), 2) if pedidos else 0.0, "desconto_total": round(desconto, 2),
            "margem_bruta": margem, "margem_pct": round(margem / receita_c * 100, 1) if receita_c else None,
            "por_dia": sorted(por_dia.values(), key=lambda x: x["dia"]), "por_forma": por_forma,
            "por_vendedor": sorted(por_vend.values(), key=lambda x: -x["total"]),
            "top_produtos": sorted(produtos.values(), key=lambda x: -x["faturamento"])[:10]}


@app.get("/api/v1/relatorios/vendas.csv", tags=["Relatórios"])
def relatorio_vendas_csv(inicio: Optional[str] = Query(None), fim: Optional[str] = Query(None),
                         user: UserModel = Depends(exigir_perfis(UserRole.ADMIN, UserRole.VENDEDOR, UserRole.FINANCEIRO)),
                         db: Session = Depends(get_db)):
    _, _, ini, fim_ = _periodo(inicio, fim)
    nomes = {u.id: u.nome for u in db.query(UserModel).all()}
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";")
    w.writerow(["Pedido", "Data", "Cliente", "Vendedor", "Entrega", "Pagamento", "Desconto", "Total", "Pago", "Situação"])
    for p in _pedidos_periodo(db, user, ini, fim_):
        w.writerow([p.codigo_pedido, _utc(p.criado_em).astimezone().strftime("%d/%m/%Y %H:%M"), p.cliente_nome,
                    nomes.get(p.vendedor_id, ""), p.tipo_entrega, p.forma_pagamento or "",
                    f"{p.desconto or 0:.2f}".replace(".", ","), f"{p.total or 0:.2f}".replace(".", ","),
                    "Sim" if p.pago else "Não", p.status.value])
    return Response(content="\ufeff" + saida.getvalue(), media_type="text/csv; charset=utf-8")


# ---- auditoria ----
@app.get("/api/v1/auditoria", tags=["Sistema"])
def ver_auditoria(limite: int = Query(100, ge=1, le=500), _: UserModel = Depends(exigir_perfis(UserRole.ADMIN)),
                  db: Session = Depends(get_db)):
    return [{"data": _utc(a.criado_em).isoformat(), "usuario": a.usuario_nome, "acao": a.acao, "detalhe": a.detalhe}
            for a in db.query(AuditoriaModel).order_by(AuditoriaModel.id.desc()).limit(limite).all()]


# ---- backup local (automático e manual) ----
BACKUP_DIR = DATA_DIR / "backups"
BACKUPS_MANTIDOS = 14


def fazer_backup_local() -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    destino = BACKUP_DIR / f"backup-{datetime.now():%Y%m%d-%H%M%S}.db"
    origem, copia = sqlite3.connect(DB_PATH), sqlite3.connect(destino)
    try:
        origem.backup(copia)
    finally:
        copia.close()
        origem.close()
    for velho in sorted(BACKUP_DIR.glob("backup-*.db"))[:-BACKUPS_MANTIDOS]:
        velho.unlink(missing_ok=True)
    return destino


def _loop_backup() -> None:
    time.sleep(60)
    while True:
        try:
            if not any(BACKUP_DIR.glob(f"backup-{datetime.now():%Y%m%d}-*.db")):
                fazer_backup_local()
        except Exception as ex:   # nunca derruba o servidor
            print(f"[AVISO] Backup automático falhou: {ex}")
        time.sleep(1800)


if os.getenv("BACKUP_AUTOMATICO", "1") != "0":
    threading.Thread(target=_loop_backup, daemon=True).start()


@app.get("/api/v1/sistema/backups", tags=["Sistema"])
def listar_backups(_: UserModel = Depends(exigir_perfis(UserRole.ADMIN))):
    arqs = sorted(BACKUP_DIR.glob("backup-*.db"), reverse=True) if BACKUP_DIR.exists() else []
    return [{"nome": a.name, "mb": round(a.stat().st_size / 1_048_576, 2)} for a in arqs]


@app.post("/api/v1/sistema/backups", tags=["Sistema"])
def criar_backup(admin: UserModel = Depends(exigir_perfis(UserRole.ADMIN)), db: Session = Depends(get_db)):
    arq = fazer_backup_local()
    auditar(db, admin, "BACKUP_MANUAL", arq.name)
    db.commit()
    return {"nome": arq.name}


@app.get("/api/v1/sistema/backups/{nome}", tags=["Sistema"])
def baixar_backup_local(nome: str, _: UserModel = Depends(exigir_perfis(UserRole.ADMIN))):
    if not re.fullmatch(r"backup-\d{8}-\d{6}\.db", nome) or not (BACKUP_DIR / nome).exists():
        raise HTTPException(status_code=404, detail="Backup não encontrado.")
    return FileResponse(BACKUP_DIR / nome, filename=nome, media_type="application/octet-stream")


# ==========================================
# 11. EXECUÇÃO COMO PROGRAMA (.exe ou "python main.py")
# ==========================================
def _ips_locais() -> list:
    import socket
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"ConnectFood {VERSAO} | dados em: {DATA_DIR}")
    print(f"Neste computador: http://127.0.0.1:{port}")
    if host in ("0.0.0.0", "::"):
        for ip in _ips_locais():
            print(f"Na rede interna:  http://{ip}:{port}")
    uvicorn.run(app, host=host, port=port)
