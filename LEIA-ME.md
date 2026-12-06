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
