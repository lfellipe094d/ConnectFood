# ConnectFood 3.2 – Manual de instalação

Este manual cobre **todos os arquivos** do pacote `connectfood-v31.zip`. Leia a seção 1 e siga as etapas na ordem.
Não testei a instalação em cliente: faça primeiro a Etapa 3 (teste no seu computador).

---

## 1. Visão geral

| Parte | O que é | Quem usa |
|---|---|---|
| **Servidor** (`servidor/`) | O sistema: banco de dados + telas. Um por empresa. | Roda no PC da empresa ou na nuvem |
| **Cliente** (`cliente/`) | Janela `ConnectFood.exe` que abre o servidor da empresa | PCs dos funcionários |
| **Central** (`central/`) | Painel do fornecedor (só você) | Você |
| **Scripts** (`scripts/`) | Atalhos `.bat` para instalar, iniciar e gerar os `.exe` | Você |

**Regra de ouro:** cada empresa tem o seu próprio servidor e o seu próprio banco. Nunca compartilhe um servidor entre empresas.

Existem dois formatos de instalação por empresa:
- **A) Rede interna:** o servidor roda num PC sempre ligado na empresa (seção 5).
- **B) Nuvem:** o servidor roda no Render, uma instância por empresa (seção 8).

---

## 2. Todos os arquivos e para que servem

| Arquivo | Função |
|---|---|
| `LEIA-ME.md` | Resumo do pacote e das novidades da versão 3.1 |
| `MANUAL-DE-INSTALACAO.md` | Este manual |
| `.gitignore` | Impede enviar dados e segredos ao GitHub |
| **servidor/** | |
| `main.py` | Programa do servidor (API, banco, regras de venda, estoque, entrega, rastreio, usuários) |
| `index.html` | Tela única do sistema (PDV, pedidos, separação, logística, bordo, rastreio, usuários) |
| `sw.js`, `manifest.webmanifest`, `icon.svg`, `icon-192.png`, `icon-512.png` | Permitem instalar o sistema como aplicativo no tablet/celular/PC |
| `requirements.txt` | Lista das bibliotecas Python |
| `Dockerfile` | Receita para publicar o servidor na nuvem (Render) |
| `.env.example` | Modelo das variáveis de configuração |
| **cliente/** | |
| `launcher.py` | Cliente leve: abre o sistema numa janela do Edge/Chrome (alternativa simples) |
| **desktop/** | **Aplicativo Windows definitivo (traz o próprio navegador)** |
| `main.js`, `preload.js`, `util.js` | Programa do aplicativo (conexão, servidor local, menus) |
| `pages/*.html` | Telas de conexão, sem conexão e carregando |
| `package.json`, `electron-builder.*.json`, `config-padrao.json` | Configuração para gerar os instaladores e endereço pré-configurado |
| **central/** | |
| `central.py`, `central.html` | Painel do fornecedor (empresas, status, suspensão, backups) |
| `requirements.txt`, `Dockerfile`, `.env.example` | Dependências, publicação na nuvem e variáveis do painel |
| `central_app.py` | Programa do `ConnectFood-Central.exe` (inicia o painel no Windows) |
| **scripts/** | |
| `instalar.bat` | Instala as bibliotecas do servidor (uma vez) |
| `iniciar.bat` | Inicia o servidor neste computador (http://127.0.0.1:8000) |
| `iniciar-rede.bat` | Inicia o servidor para os outros aparelhos da rede |
| `liberar-firewall.bat` | Libera a porta 8000 no Windows (executar como administrador) |
| `iniciar-central.bat` | Inicia o painel central neste computador (http://127.0.0.1:9000) |
| `gerar-central-exe.bat` | Gera `ConnectFood-Central.exe` em `dist-central/` |
| `gerar-servidor-exe.bat` | Gera `ConnectFood-Servidor.exe` em `dist-servidor/` |
| `gerar-cliente-exe.bat` | Gera `ConnectFood.exe` em `dist-cliente/` |
| `gerar-instalador-cliente.bat` | Gera o instalador definitivo que conecta ao Render ou à rede (aceita o endereço como parâmetro) |
| `gerar-instalador-completo.bat` | Gera o instalador definitivo com o servidor dentro |
| `iniciar-desktop.bat` | Abre o aplicativo em modo de teste |
| **docs/** | |
| `ARQUITETURA.md` | Decisões, limites (GPS, HTTPS) e o que falta fazer |
| `servidor.env.exemplo` | Modelo do `.env` do servidor em PC |

Pastas criadas automaticamente: `dados/` (banco e chave de login), `dist-servidor/`, `dist-cliente/`, `build/`, `central_data/`.

---

## 3. Preparar o seu computador (uma vez)

1. **Python 3.12 ou mais novo:** baixe em python.org e, na instalação, marque **Add python.exe to PATH**.
   Teste no PowerShell: `python --version`.
2. Extraia o zip em uma pasta simples, por exemplo `C:\ConnectFood`. Evite extrair dentro de outro zip ou do OneDrive.
3. Dê dois cliques em `scripts\instalar.bat` e espere terminar.

### Teste local
1. Dê dois cliques em `scripts\iniciar.bat` e **deixe a janela preta aberta**. O navegador abre em `http://127.0.0.1:8000`.
2. Clique em **Acesso do administrador > Primeiro acesso**, crie o administrador e entre.
3. Teste: cadastre um produto, faça uma venda com **Finalizar e separar** e veja se a etiqueta abre.

---

## 4. Configurar o sistema (primeiro acesso da empresa)

1. **Produtos:** aba Produtos. Para vidro vendido por corte, escolha *Vendido por: m²*. Preencha espessura, cor, estoque mínimo e preço.
2. **Usuários e acessos:** crie vendedores, estoquistas e motoristas. O sistema sugere o login e gera uma senha provisória;
   a pessoa cria a própria senha no primeiro acesso. Anote a senha mostrada na caixa amarela.
3. **Regras da empresa:** marque *Vendedor pode separar o pedido na própria venda* se a loja é pequena e o vendedor também separa.
4. **Clientes:** cadastre os clientes frequentes (endereço e bairro preenchem a entrega automaticamente).
5. Tema: botão **Tema** no rodapé alterna Moderno e Clássico.

---

## 5. Formato A – Servidor na rede interna da empresa

### 5.1 Gerar o servidor (no seu computador)
1. Dê dois cliques em `scripts\gerar-servidor-exe.bat`. Demora alguns minutos.
2. Sai a pasta `dist-servidor\` com `ConnectFood-Servidor.exe` e um arquivo `.env`.
3. Abra o `.env` no Bloco de Notas e troque `EMPRESA_NOME` pelo nome da empresa. Não mexa em `HOST=0.0.0.0` nem `PORT=8000`.
   Recomendado: tire o `#` da linha `SUPORTE_TOKEN=` e escreva um segredo longo e exclusivo desta empresa (guarde-o). Ele permite redefinir a senha do administrador depois.

### 5.2 Instalar no PC servidor da empresa
O PC servidor precisa ficar **ligado durante o expediente**. Recomenda-se um computador fixo, não um notebook que dorme.
1. Copie a pasta `dist-servidor` inteira para o PC, por exemplo em `C:\ConnectFood-Servidor`.
2. Execute `scripts\liberar-firewall.bat` nesse PC (botão direito > Executar como administrador). Se você não copiou a pasta `scripts`,
   rode no PowerShell como administrador:
   `netsh advfirewall firewall add rule name="ConnectFood 8000" dir=in action=allow protocol=TCP localport=8000`
3. No roteador, **reserve um IP fixo** para esse PC (reserva de DHCP), para o endereço não mudar.
4. Dê dois cliques em `ConnectFood-Servidor.exe`. A janela mostra algo como `Na rede interna: http://192.168.0.10:8000`.
   **Anote esse endereço.**
5. Abra o endereço no navegador do próprio PC, crie o administrador em **Acesso do administrador > Primeiro acesso** e siga a seção 4.
6. Para iniciar junto com o Windows: `Win + R`, digite `shell:startup` e coloque ali um atalho para o `.exe`.

Os dados da empresa ficam na pasta `dados\` ao lado do `.exe`. **Essa pasta é a empresa**: não a apague.

### 5.3 Instalar o cliente nos outros PCs
1. No seu computador, rode `scripts\gerar-cliente-exe.bat`. Antes, abra `cliente\launcher.py` e troque `DOMINIO` pelo seu domínio
   (só é usado para códigos curtos; endereços de rede interna funcionam sem isso). O cliente abre o sistema numa janela do Microsoft Edge (já instalado no Windows 10/11) ou do Chrome; não precisa instalar mais nada.
2. Copie `dist-cliente\ConnectFood.exe` para cada PC.
3. Na primeira abertura, digite o endereço do servidor, por exemplo `192.168.0.10:8000`. Ele é guardado.
4. Para trocar de servidor depois: execute `ConnectFood.exe --trocar`.

### 5.4 Tablets e celulares da rede interna
Abra `http://192.168.0.10:8000` no navegador. Para ter um ícone: no Chrome, menu > **Adicionar à tela inicial**.
**Atenção:** o GPS não funciona em `http://` (seção 7).

### 5.5 Backup (formato A)
Com o servidor **fechado**, copie a pasta `dados\` para um pendrive ou nuvem. Faça isso pelo menos uma vez por semana.
Para restaurar: feche o servidor, apague a `dados\` atual e coloque a cópia no lugar.

---

## 6. Rodando sem .exe (testes ou instalações simples)
No PC servidor com Python instalado: `scripts\instalar.bat` e depois `scripts\iniciar-rede.bat`.

---

## 7. Tablet do caminhão: GPS, HTTPS e tela dividida

- **GPS só funciona em HTTPS** (ou `localhost`). Tablet em `http://192.168...` NÃO envia localização. Duas saídas:
  1. usar o formato B (nuvem), que já tem HTTPS; ou
  2. expor o servidor da empresa por um túnel com HTTPS (por exemplo Cloudflare Tunnel ou Tailscale; siga a documentação de cada um).
- No tablet, abra o endereço HTTPS no Chrome, entre como motorista, aceite a permissão de **Localização** e toque em **Iniciar turno (GPS)**.
- Use **Modo noturno** à noite. A tela fica ligada durante o turno.
- **Ao abrir o Google Maps, o sistema para de enviar a posição** (limite dos apps web). Use a **tela dividida** do tablet com os dois apps lado a lado.
- Instalar como app: Chrome > menu > **Instalar app** (ou Adicionar à tela inicial).

---

## 8. Formato B – Servidor na nuvem (Render)

O Render tem planos pagos que ficam sempre ligados e permitem disco persistente. Confira preços e nomes de campos no site, pois mudam.

### 8.1 Preparar o GitHub
1. Crie um repositório **privado** no GitHub e envie o conteúdo da pasta `connectfood` (com `servidor/` e `central/`).
2. Antes do envio, confirme que não vão `dados/`, `.env`, `.secret_key` nem arquivos `.db` (o `.gitignore` do pacote já bloqueia).
   Sem Git instalado, use **Add file > Upload files** no site e arraste só as pastas necessárias.

### 8.2 Criar o Central primeiro (opcional, mas recomendado)
No Render: **New > Web Service**, escolha o repositório.
- Language: **Docker** · Root Directory: **central** · Instance Type: **Starter**
- Disk: mount path `/data`, 1 GB
- Variáveis: `CENTRAL_USUARIO=admin`, `CENTRAL_SENHA` (forte), `CENTRAL_SECRET` (texto longo), `CENTRAL_DATA_DIR=/data`, `CENTRAL_DOMINIO` (se tiver domínio)

### 8.3 Criar um servidor por empresa
1. No Central: **Nova empresa** (nome, código, mensalidade, vencimento). Copie o bloco **Variáveis de implantação**.
2. No Render: **New > Web Service**, mesmo repositório.
   - Language **Docker** · Root Directory **servidor** · Starter
   - Disk: mount path `/data`, 1 GB
   - Cole as variáveis (`EMPRESA_NOME`, `SECRET_KEY`, `SUPORTE_TOKEN`, `DATA_DIR=/data`) e acrescente `PORT=8000`
   - Health Check Path: `/saude`
   - Se o log disser que não encontra o Dockerfile, use Dockerfile Path `./servidor/Dockerfile` e Docker Build Context `./servidor`.
3. Quando publicar, copie o endereço (`https://...onrender.com`) e, no Central, **Editar** a empresa e cole o endereço.
4. Clique em **Verificar**: deve aparecer *Online*.
5. Abra o endereço da empresa, crie o administrador em **Primeiro acesso** (ou use **Resetar senha do admin** no Central).

### 8.4 Testar o disco (obrigatório)
Cadastre um produto, faça **Manual Deploy > Deploy latest commit** e confira se ele continua lá. Se sumir, o disco não está em `/data`.

### 8.5 Conectar o cliente Windows
Abra `ConnectFood.exe` e digite o endereço HTTPS da empresa (ou o código, se configurou `DOMINIO`).

---

## 9. Painel Central (só você)

- **No seu computador:** `scripts\iniciar-central.bat` (define a senha e abre `http://127.0.0.1:9000`; usuário `admin`).
- **Na nuvem:** seção 8.2.
- Funções: ver quem está online, versão, vencimento, **suspender/reativar** acesso, **resetar senha do admin**, **backup agora** e baixar o último backup
  (o Central também copia cada empresa a cada 24 h e guarda as 14 últimas).
- **Limite:** o Central só alcança servidores acessíveis pela internet (formato B). Servidores em rede interna (formato A) não aparecem.
  A solução prevista é licença assinada (ainda não implementada; veja `docs/ARQUITETURA.md`).
- Teste local do Central com uma empresa local: no `servidor\.env` coloque `SUPORTE_TOKEN=` com o valor mostrado em *Variáveis de implantação*
  e cadastre a empresa com endereço `http://127.0.0.1:8000`.

---

## 10. Atualizar o sistema
- **Formato A:** gere o servidor de novo (`gerar-servidor-exe.bat`), feche o servidor da empresa, troque **só o `.exe`** (mantenha `.env` e `dados\`) e abra.
  Colunas novas do banco são criadas sozinhas.
- **Formato B:** altere os arquivos, envie ao GitHub; o Render publica sozinho. Faça fora do horário da loja (há uma breve interrupção).
- Depois de atualizar, os navegadores podem mostrar a tela antiga: aperte **Ctrl+Shift+R**.

---

## 11. Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| `python` não é reconhecido | Python não está no PATH. Reinstale marcando *Add python.exe to PATH* e abra um novo terminal |
| `ModuleNotFoundError: No module named 'jwt'` | Rode `scripts\instalar.bat` (ou `python -m pip install -r servidor\requirements.txt`) |
| `Could not import module "main"` | O terminal está na pasta errada. Use `scripts\iniciar.bat` |
| Abre uma versão antiga do sistema | Há outro programa na porta 8000. No PowerShell: `Get-NetTCPConnection -LocalPort 8000 -State Listen \| ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }`. Depois Ctrl+Shift+R |
| `no such column` ao entrar | Banco de outra versão. Use um banco novo (apague `dados\sistema_vidracaria.db` só em testes) |
| Outros aparelhos não abrem o sistema | Servidor iniciado sem `HOST=0.0.0.0`, firewall bloqueando ou IP mudou. Use `iniciar-rede.bat`/`.env` e `liberar-firewall.bat` |
| `pyinstaller` não é reconhecido / falha ao gerar `.exe` | Os scripts já usam `python -m PyInstaller`. Confira `python --version` e a internet. Erro de "symbolic link": ative o Modo de desenvolvedor do Windows |
| Cliente `.exe` abre janela vazia | Servidor desligado ou endereço errado. Teste o endereço no navegador; `ConnectFood.exe --trocar` |
| GPS não envia posição | Falta HTTPS, permissão de localização ou o app foi para segundo plano (seção 7) |
| Esqueci a senha do administrador | Formato B: Central > Resetar senha do admin. Formato A: veja a nota abaixo da tabela |
| Render: o serviço cai logo ao iniciar | Falta o disco em `/data` ou `PORT`. Veja a aba **Logs** do Render |

**Resetar a senha do administrador no formato A.** Funciona se o `.env` do servidor tiver `SUPORTE_TOKEN=` com um segredo só seu
(use um valor diferente por empresa e guarde-o com você). Com o servidor ligado, no PowerShell de qualquer PC da rede:

```
Invoke-RestMethod -Method Post -Uri http://192.168.0.10:8000/api/v1/suporte/resetar-admin -Headers @{"X-Suporte-Token"="SEU-TOKEN"} -ContentType "application/json" -Body '{"usuario":null,"nova_senha":"Troque123"}'
```

Troque o endereço, o token e a senha. A resposta mostra o usuário do administrador que recebeu a nova senha.
Sem `SUPORTE_TOKEN` configurado essa rota não existe, então **defina o token na instalação** (passo 5.1).

---

## 12. Segurança (checklist)
- [ ] Senhas fortes no administrador e no `CENTRAL_SENHA`; Central apenas em HTTPS.
- [ ] `.env`, `dados/`, `.secret_key` e `.db` fora do GitHub.
- [ ] `SUPORTE_TOKEN` só no Central e no servidor da empresa; nunca no `.exe`.
- [ ] Backups semanais fora do PC (formato A) e teste de restauração.
- [ ] Contrato e LGPD revisados antes de vender: você passa a cuidar de dados de clientes das empresas.
- [ ] O comprovante não tem valor fiscal; nota fiscal (NF-e/NFC-e) não está incluída.

## 13. Checklist de entrega a uma empresa
- [ ] Servidor instalado e anotado o endereço (IP fixo ou HTTPS).
- [ ] Administrador criado; produtos, clientes e usuários cadastrados.
- [ ] `ConnectFood.exe` instalado nos PCs e testado.
- [ ] Tablet do motorista testado em HTTPS com GPS e mapa na aba Rastreio.
- [ ] Rotina de backup combinada (e feita uma vez).
- [ ] Empresa cadastrada no Central (formato B) com vencimento.


---

## 14. Novidades da 3.2: como usar

1. **Caixa** (aba Caixa): no início do expediente, *Abrir caixa* com o troco inicial. Use *Sangria* para retirar dinheiro e *Suprimento* para reforçar.
   No fim do dia, conte o dinheiro da gaveta e use *Fechar caixa*: o sistema mostra o esperado, o contado e a diferença.
   Para obrigar o uso do caixa, marque *Exigir caixa aberto* em Configurações.
2. **Venda a prazo:** na venda, escolha *A prazo* e informe o vencimento (se vazio, usa o prazo padrão das Configurações).
   Em **A receber** aparecem os saldos; use *Receber* para baixar parcial ou total. Vencidos ficam em destaque e no selo da aba.
3. **Relatórios:** escolha o período, *Gerar relatório* e, se quiser, *Baixar CSV (Excel)*.
   A margem é estimada com o custo cadastrado no produto (informe o custo nas entradas de mercadoria).
4. **Estoque** (aba Produtos): *Entrada de mercadoria* (com fornecedor e custo), *Ajuste de inventário ou perda* e o botão *Movimentos* em cada produto.
5. **Configurações** (só administrador): dados da empresa para o comprovante, desconto máximo do vendedor (acima disso só o administrador),
   prazo padrão, validade do orçamento, limite de velocidade, backups e auditoria das últimas ações.
6. **Backup automático:** o servidor guarda uma cópia por dia em `dados\backups` (as 14 mais recentes). Baixe-as em Configurações e guarde fora do computador.
   Para desligar: variável `BACKUP_AUTOMATICO=0`.
7. **Login protegido:** após 5 senhas erradas seguidas, aquele usuário fica bloqueado por alguns minutos naquele aparelho.


---

## 15. Aplicativo Windows definitivo (sem Edge nem Chrome)

O aplicativo da pasta `desktop/` traz o próprio navegador (Electron) dentro do instalador. Não depende de Edge, Chrome, WebView2 nem Python no computador do cliente.
Ele vira um programa normal do Windows, com atalho na área de trabalho e no menu Iniciar.

### Dois instaladores
| Instalador | Quando usar | Como gerar |
|---|---|---|
| **Cliente** | O servidor está no Render ou em outro PC da rede | `scripts\gerar-instalador-cliente.bat https://empresa.onrender.com` |
| **Completo** | O servidor deve rodar dentro do próprio computador | `scripts\gerar-instalador-completo.bat` |

- No **cliente**, o endereço informado já vai dentro do instalador: o usuário só instala e abre. Sem endereço, o aplicativo pergunta na primeira abertura e usa **Testar conexão**.
  Gere um instalador por empresa (cada um com o endereço dela).
- No **completo**, o aplicativo inicia o servidor escondido e abre o sistema. Os dados ficam em `%APPDATA%\ConnectFood\dados`.
  Marque *Permitir que outros aparelhos da rede acessem* na tela de conexão para atender outros PCs e tablets (libere a porta 8000 no Firewall e reserve um IP fixo).
- Os instaladores saem em `dist-desktop\` (`ConnectFood-Setup-3.2.0.exe` e `ConnectFood-Completo-Setup-3.2.0.exe`). São grandes porque trazem o navegador.

### Para gerar (no seu computador)
1. Instale o **Node.js LTS** (nodejs.org) e tenha o Python (seção 3). Precisa de internet.
2. Rode o `.bat` desejado (dois cliques ou pelo PowerShell). Demora alguns minutos.
3. Se o erro citar "symbolic link": ative o **Modo de desenvolvedor** do Windows (Configurações > Sistema > Para desenvolvedores) ou rode como administrador.

### No dia a dia
- Trocar de servidor: menu **Arquivo > Alterar servidor** (Ctrl+Shift+S). Recarregar: F5. Zoom e tela cheia: menu **Exibir**.
- Etiquetas e comprovantes abrem em janelas do próprio aplicativo e imprimem pela impressora do Windows. Links do Google Maps abrem no navegador do Windows.
- Se faltar conexão, aparece uma tela com **Tentar novamente** e **Alterar servidor**.

### Atualizações
- **Cliente (Render ou rede):** a tela vem do servidor, então atualizar o servidor já atualiza todos os computadores. Só gere um instalador novo se mudar o próprio aplicativo (pasta `desktop/`).
- **Completo:** o servidor está dentro do instalador. Gere um instalador novo e instale por cima; os dados em `%APPDATA%` são mantidos.

### Limites
- O instalador não é assinado: o Windows pode mostrar o aviso do SmartScreen ("Mais informações > Executar assim mesmo"). Um certificado de assinatura de código resolve (é pago).
  Alguns antivírus também reclamam de programas feitos com PyInstaller; se acontecer, avise o antivírus que o arquivo é seu.
- O aplicativo é para PCs. O **GPS do caminhão** continua no tablet, pelo navegador com HTTPS (seção 7). Android nativo ainda não existe.


---

## 16. ConnectFood Central como programa (.exe)

O `ConnectFood-Central.exe` inicia o painel do fornecedor no seu computador, sem terminal, e abre no navegador.

**Gerar:** `scripts\gerar-central-exe.bat` (precisa do Python e de internet). O programa sai em `dist-central\ConnectFood-Central.exe`.

**Usar**
1. Dê dois cliques no `.exe`. Na primeira vez ele cria uma senha para o painel e mostra um aviso: clique em **Mostrar senha** e anote.
2. O painel abre em `http://127.0.0.1:9000` (usuário `admin`). A janelinha do programa tem os botões *Abrir painel*, *Mostrar/Copiar senha*, *Pasta de dados* e *Encerrar*.
3. Fechar a janelinha encerra o painel. Se abrir o `.exe` de novo com o painel já rodando, ele só abre o navegador.

**Onde ficam os dados:** `%APPDATA%\ConnectFoodCentral`
- `.env`: usuário, senha e chave do painel (edite para trocar a senha e reabra o programa). Troque também `CENTRAL_DOMINIO` pelo seu domínio.
- `central_data\central.db`: empresas e tokens de suporte. `central_data\backups\`: backups das empresas.
- **Faça cópia dessa pasta.** Ela guarda os tokens de suporte de todas as empresas: proteja-a e use senha de Windows.

**Limites**
- O painel e os **backups automáticos** só funcionam com o programa aberto e o computador ligado. Para acompanhar as empresas 24 horas, hospede o Central no Render ou em um servidor (seção 8.2).
- Ele só alcança servidores que o seu computador consegue acessar (nuvem; ou a rede local, se você estiver nela). Servidores dentro da rede do cliente continuam fora do alcance (veja `docs/ARQUITETURA.md`).
- Por padrão só este computador acessa o painel (`127.0.0.1`). Para liberar na rede, defina `CENTRAL_HOST=0.0.0.0` no `.env` (proteja bem a senha).
- O instalador não é assinado: o Windows pode mostrar o aviso do SmartScreen.
