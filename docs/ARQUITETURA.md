# Arquitetura e plano

## 1. Isolamento entre empresas (SaaS sem conflito)
**Cada empresa tem o seu próprio servidor e o seu próprio banco.** Não existe banco compartilhado, então
empresas concorrentes nunca se enxergam e nenhum login vale em outra empresa (cada servidor tem a sua chave de assinatura).
Dois formatos, o mesmo código:

| | A) Rede interna da empresa | B) Nuvem (uma instância por empresa) |
|---|---|---|
| Onde roda | `ConnectFood-Servidor.exe` num PC sempre ligado na empresa | Render/VPS, um serviço + disco por empresa |
| Dados | pasta `dados` no PC da empresa | disco persistente `/data` |
| Acesso de fora (caminhão) | precisa de túnel/VPN (item 3) | já tem HTTPS |
| Seu painel central | não alcança (item 4) | alcança |
| Custo | sem mensalidade de hospedagem | serviço + disco por empresa |

## 2. Instalar o formato A (rede interna)
1. `scripts\gerar-servidor-exe.bat` gera `dist-servidor\ConnectFood-Servidor.exe` (precisa de Python no seu PC).
2. Copie a pasta `dist-servidor` para o PC servidor da empresa e edite o `.env` (nome da empresa).
3. `scripts\liberar-firewall.bat` (como administrador) e reserve um IP fixo para esse PC no roteador.
4. Abra o .exe: ele mostra os endereços da rede (`http://192.168.x.x:8000`). Crie o administrador em "Primeiro acesso".
5. Nos outros PCs, instale o `ConnectFood.exe` (`scripts\gerar-cliente-exe.bat`) e informe o endereço.
6. Backup: copie a pasta `dados` com o servidor fechado (ou use o backup do Central, no formato B).

## 3. Pontos críticos (leia antes de prometer ao cliente)
- **GPS exige HTTPS.** O navegador só libera a localização em `https://` ou `localhost`. Tablets acessando
  `http://192.168...` NÃO enviam GPS. Soluções: túnel com HTTPS (ex.: Cloudflare Tunnel ou Tailscale, conforme a documentação
  de cada um) ou hospedar a instância na nuvem (formato B). Para testes no PC, `localhost` funciona.
- **GPS em segundo plano.** Um app web para de enviar posição quando vai para segundo plano (ex.: ao abrir o app do Google Maps).
  Por isso a tela Bordo orienta usar tela dividida no tablet. Para rastreio contínuo de verdade, o próximo passo é um app Android
  nativo com serviço de localização em segundo plano.
- **Mapas.** Navegação usa links do Google Maps (grátis, sem chave). O mapa de rastreio usa OpenStreetMap + Leaflet (grátis).
  Mapa do Google embutido exige chave de API com faturamento no Google; só vale se o cliente quiser.

## 4. Painel que só você acessa
- **Formato B:** o `central/` já gerencia as instâncias (online, suspender, resetar admin, backup, variáveis de implantação).
- **Formato A:** o Central não enxerga a rede interna do cliente. O caminho recomendado é **licença assinada**: o Central emite um
  arquivo de licença (empresa, validade, nº de usuários) assinado com a sua chave privada; o servidor da empresa confere com a
  chave pública embutida e bloqueia após o vencimento. Funciona offline e só você emite. **Ainda não implementado.**

## 5. Estado atual
| Pedido | Situação |
|---|---|
| Separação integrada à venda | Pronto |
| Navegação Google Maps / rota completa | Pronto (links) |
| Telemetria + rastreio com mapa e trilha | Pronto (limites do item 3) |
| Tablet / caminhão / modo noturno | Pronto (CSS adaptativo + modo Bordo) |
| UI atualizada (Moderno/Clássico) | Pronto |
| Criação de logins adaptativa | Pronto (perfis, senha provisória, troca obrigatória) |
| .exe: servidor e cliente | Primeiros passos prontos (scripts); não testados aqui |
| Isolamento por empresa (rede interna) | Pronto por desenho (um servidor por empresa) |
| Painel central | Pronto para o formato B; formato A depende de licença |
| Licença assinada | A fazer |
| App Android nativo (GPS contínuo) | A fazer |
| Impressão térmica direta, NF-e, financeiro, produção/plano de corte | A fazer |

Não testei a execução (sem ambiente do FastAPI aqui): teste o fluxo completo em um computador antes de instalar em cliente.
