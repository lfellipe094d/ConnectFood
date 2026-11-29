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
- mesas, mapa de salão, comandas e divisão de conta;
- KDS/tela de cozinha por estação, impressão de pedidos e tempos de preparo;
- integração com delivery/marketplaces e gestão de entregadores;
- fichas técnicas, baixa automática de ingredientes por receita e CMV real;
- adicionais, tamanhos, pontos de carne, observações e montagem de combos;
- integração fiscal (NFC-e), TEF e Pix dinâmico;
- testes automatizados completos do fluxo gastronômico.

**Não migre o banco de dados do ConnectGlass.** Crie uma base nova para o ConnectFood. O backend ainda conserva nomes internos de algumas entidades e rotas herdadas; isso não altera o nome apresentado ao usuário, mas é um ponto de refatoração antes de uma versão comercial.
