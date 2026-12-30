# ConnectFood — PDV e Gestão para Restaurantes

**Primeira versão adaptada da arquitetura ConnectGlass 3.3.**  
Produto independente da linha Connect, voltado a restaurantes, lanchonetes, cafés e operações de alimentação.

## O que já está nesta base

- PDV para registrar pedidos e itens do cardápio.
- Cadastro de clientes e itens, com preço, custo e controle de estoque.
- Fluxo de pedidos com estados apresentados como: orçamento, aguardando preparo, em preparo, pronto para retirada/entrega, saiu para entrega e concluído.
- Caixa: abertura, suprimentos, sangrias e fechamento.
- Contas a receber e recebimentos parciais/totais.
- Relatórios de vendas, formas de pagamento, produtos e exportação CSV.
- Usuários e permissões, auditoria e backups.
- Aplicação web responsiva e instalável (PWA), além da estrutura desktop/launcher.
- Central e Gateway preservados para gestão de instâncias/empresas.

## Versão 3.3 – modelo de interface do ConnectFit (substitua `servidor/index.html` e `servidor/sw.js`)

- Cabeçalho, menu, tela de login e estilo seguem o `index.html` do ConnectFit, com as cores e os módulos do ConnectFood.
- Corrige a tela em branco da 3.2 (o script parava antes de abrir o login).
- Visão geral na ordem do ConnectFit, com um só gráfico de vendas.
- Entregador: menu lateral aberto pelo botão de três traços.

## Versão 3 – garçom, caixa, itens por peso e novo Delivery (substitua `servidor/main.py`, `index.html` e `sw.js`)

- **Perfil Garçom:** lança a conta da mesa e envia à cozinha (Mesas, Pedido, Cardápio, Calculadoras). Não dá desconto nem recebe pagamento.
- **Perfil Caixa:** PDV de balcão, abertura e fechamento do caixa, contas a receber, clientes e despacho do Delivery. Não vê relatórios completos.
- **Largura e altura removidas.** O item agora tem quantidade, **peso em gramas** (para itens vendidos a quilo, com a unidade "A quilo (pesado na balança)") e **observação do item** (sem cebola, ao ponto), que vai para a Cozinha. O estoque dos itens a quilo baixa em kg.
- **Delivery novo:** painel único com Em preparo, Prontos para sair, Em rota e Entregues hoje; envio de vários pedidos ao entregador de uma vez; **taxa de entrega por zona** somada ao total; endereço com referência e telefone. A opção Transportadora foi retirada do pedido.
- **Zonas de entrega** (antes "rotas") agora têm taxa.
- **Mapa do Delivery com alfinetes e rastreamento ao vivo** dos entregadores (trilha de 1, 4, 8 ou 24 h). O entregador liga "Compartilhar minha localização" em Minhas entregas; nada é enviado antes disso e o aviso fica visível. Precisa de https (ou localhost).
- Banco existente: as colunas novas (taxa da zona, taxa e alfinete do pedido) são criadas sozinhas na primeira execução. Itens antigos com medidas aparecem como peso em gramas.

## Versão 2 – interface moderna e novas funções (substitua `servidor/main.py`, `index.html` e `sw.js`)

**Mesmo padrão do ConnectGlass 3.5, com identidade própria (laranja):**
- Tema claro ou escuro (segue o aparelho na primeira vez), menu flutuante que se esconde (botão no topo ou Ctrl+B), busca rápida Ctrl+K, sino de avisos, cartões com marcas de canto e números em fonte técnica.

**Funções novas:**
- **Cozinha (KDS):** fila com cronômetro por pedido (verde, amarelo, vermelho), observação do cliente em destaque, botões Pronto e Comanda, coluna de prontos e atualização automática a cada 15 s.
- **Mesas:** mapa do salão (livre, ocupada, conta), valor e tempo por mesa, atalhos para lançar pedido, dividir conta e receber. Na tela de pedido há botões Balcão e Mesa 1…N.
- **Calculadoras:** dividir a conta com gorjeta e preço do prato pelo CMV desejado.
- **Cardápio impresso** direto do cadastro de itens.
- **Início:** saudação, vendas dos últimos 7 dias e bloco de notas. **Pedidos:** exportar CSV. **Avisos:** pedidos esperando há mais de 20 min, estoque baixo, contas vencidas, delivery pronto.
- **Perfil Financeiro:** Caixa, A receber e Relatórios de todas as vendas, consulta sem alterar pedidos ou estoque.

**Correção importante:** na versão 1 os pedidos de delivery chegavam a "Pronto" e ficavam parados, porque as telas de entrega estavam escondidas. Agora **Delivery**, **Zonas de entrega** e **Minhas entregas** (entregador) estão disponíveis de novo.

## Estrutura

- `servidor/`: aplicação FastAPI, interface e banco de dados.
- `central/`: painel administrativo do fornecedor.
- `gateway/`: direcionamento para a instância de cada restaurante.
- `desktop/` e `cliente/`: execução desktop e launcher.
- `scripts/`: rotinas de instalação e geração de executáveis.
- `docs/`: arquitetura e instruções.

## Como executar localmente

1. Instale Python 3.11 ou superior.
2. Abra a pasta `connectfood`.
3. Execute `scripts\instalar.bat`.
4. Execute `scripts\iniciar.bat`.
5. Acesse `http://127.0.0.1:8000`.
6. Crie o primeiro usuário administrador na tela de primeiro acesso.

Para instalar dependências manualmente:

```bash
pip install -r servidor/requirements.txt
python servidor/main.py
```

## Importante: escopo desta versão

Esta entrega é uma **adaptação funcional inicial**, não uma suíte de restaurante finalizada. O fluxo de pedido, cadastro, estoque, caixa, financeiro e relatórios foi reaproveitado e reidentificado para alimentação.

Ainda precisam ser desenvolvidos e testados como módulos próprios antes de comercializar:
- comandas persistentes por mesa no servidor e divisão de itens entre pessoas (hoje as mesas são identificadas pelo nome "Mesa N");
- KDS por estação (chapa, bar, sobremesas) e impressão automática;
- integração com delivery/marketplaces e gestão de entregadores;
- fichas técnicas, baixa automática de ingredientes por receita e CMV real;
- adicionais, tamanhos, pontos de carne, observações e montagem de combos;
- integração fiscal (NFC-e), TEF e Pix dinâmico;
- testes automatizados completos do fluxo gastronômico.

**Não migre o banco de dados do ConnectGlass.** Crie uma base nova para o ConnectFood. O backend ainda conserva nomes internos de algumas entidades e rotas herdadas; isso não altera o nome apresentado ao usuário, mas é um ponto de refatoração antes de uma versão comercial.

## Ajuste da barra lateral
- **Barra lateral:** abre expandida, com todos os módulos, e o botão no topo (ou Ctrl+B) recolhe para só os ícones (passe o mouse para ver o nome; os avisos continuam visíveis). A escolha fica salva. A barra e os botões de busca/avisos **não aparecem na tela de login**. No celular e no tablet a barra continua embaixo.


## Atualização 3.2 — painel gerencial e usabilidade

- Dashboard inicial com série de vendas dos últimos sete dias e total de pedidos no período.
- Pesquisa global (Ctrl+K) em pedidos, clientes, produtos e módulos permitidos ao usuário.
- Alternância rápida entre tema claro e escuro, mantendo a preferência local.
- Refinamento do cabeçalho, identidade visual e adaptação dos controles para telas menores.

A pesquisa global considera os registros já carregados na sessão; ela não substitui uma pesquisa paginada no servidor.
O gráfico é atualizado ao abrir/recarregar a Visão geral. Não é um fluxo de streaming em tempo real.
