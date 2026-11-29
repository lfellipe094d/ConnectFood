# Manual rápido de instalação e configuração — ConnectFood 1.0

## 1. Render: Central

1. Crie/atualize um Web Service Docker conectado ao repositório.
2. Root Directory: `central`.
3. Dockerfile: `./Dockerfile` (relativo à raiz configurada).
4. Monte Persistent Disk em `/data`.
5. Configure `CENTRAL_DATA_DIR=/data`, `CENTRAL_USUARIO`, `CENTRAL_SENHA`, `CENTRAL_SECRET`, `CENTRAL_URL_PUBLICA`, `CENTRAL_GATEWAY_URL` e `GATEWAY_TOKEN`.
6. Faça deploy e teste o login administrativo.

## 2. Render: Core

1. Crie/atualize outro Web Service Docker.
2. Root Directory: `servidor`.
3. Dockerfile: `./Dockerfile`.
4. Monte Persistent Disk em `/data` e configure `DATA_DIR=/data`.
5. Configure `EMPRESA_NOME`, `SECRET_KEY`, `CENTRAL_URL`, `CHAVE_ACESSO`, `CHAVE_LOGIN`, `URL_PUBLICA` e `GATEWAY_TOKEN`. Use os valores gerados pela Central para a empresa. O `GATEWAY_TOKEN` deve ser igual ao da Central.
6. Faça deploy e confira `/saude`.

## 3. Cadastrar empresas

Na Central, cadastre nome, código e URL da instância que atenderá a empresa. Cada empresa deve apontar para sua própria instância e banco. Copie as variáveis de implantação exibidas pela Central para o serviço correspondente. O link de acesso usa `https://<core>/ir/<codigo>/`.

## 4. Primeiro acesso

Crie o primeiro administrador com `POST /api/v1/usuarios`, enviando `X-Empresa-Chave` igual a `CHAVE_LOGIN`. Consulte o exemplo no `LEIA-ME.md`. Depois entre pela interface web com chave empresarial, usuário e senha.

## 5. Computador Windows

Para o instalador cliente: instale Node.js LTS, abra terminal em `desktop/` e execute `npm install`; depois rode `npm run dist:cliente`. O script `scripts/gerar-instalador-cliente.bat` pré-configura a URL e gera o instalador. Para o modo local completo, use `scripts/gerar-instalador-completo.bat` em Windows com Python e Node.js instalados.

## 6. Configuração alimentar inicial

1. Crie categorias pela API `POST /api/v1/categorias`.
2. Cadastre produtos no Cardápio.
3. Cadastre ingredientes em Ingredientes.
4. Configure a ficha técnica por produto em `PUT /api/v1/produtos/{id}/ficha-tecnica`.
5. Cadastre mesas se houver atendimento presencial.
6. Registre pedidos e confirme-os para aplicar baixa de ingredientes.
7. Configure entregadores como usuários com role `ENTREGADOR` para associar a pedidos delivery.

## 7. Backups e atualização

Antes de deploy, copie os bancos `connectfood.db` e `central.db` do disco persistente. Nunca remova os discos antigos até validar o novo deploy. Teste login, criação de pedido, baixa de estoque, cancelamento/estorno, pagamentos, KDS e delivery.

## 8. Observações

A versão 1.0 não deve ser tratada como sistema fiscal ou de pagamentos integrado. Emissão NFC-e/SAT, TEF, integrações de marketplace, impressão homologada e sincronização offline transacional não estão incluídos. Teste os processos reais do estabelecimento antes de produção.
