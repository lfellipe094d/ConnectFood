# ConnectFood — Site institucional

Site estático responsivo, inspirado na estrutura comercial do site ConnectGlass e adaptado ao setor alimentício.

## Estrutura
- `public/index.html` — conteúdo e estrutura da página
- `public/styles.css` — identidade visual e responsividade
- `public/script.js` — menu mobile, ano automático e CTA
- `public/config.js` — configuração do WhatsApp
- `public/assets/connectfood-icon.png` — ícone fornecido para a ConnectFood

## Configurar o botão de demonstração
Abra `public/config.js` e informe o WhatsApp comercial com código do país + DDD + número, somente dígitos.
Exemplo fictício: `5548999999999`.

Se o número ficar vazio, o botão abre o aplicativo de e-mail do visitante.

## Publicar no Render
Crie um serviço **Static Site** apontando para o repositório:
- Root Directory: `ConnectFood-Site` (ou a pasta onde estes arquivos forem colocados)
- Build Command: deixar vazio
- Publish Directory: `public`

Se os arquivos forem colocados diretamente na raiz de uma pasta chamada `Site`, use Root Directory `Site` e Publish Directory `public`.

## Observação sobre as telas
O painel exibido na página é uma prévia visual ilustrativa para apresentação comercial, não uma captura de tela de uma versão funcional do sistema. Ajuste os textos e módulos conforme os recursos efetivamente disponíveis no produto.
