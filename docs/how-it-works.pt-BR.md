# Como funciona

Guia de estudo: o que cada parte faz, por que foi feita assim e o que perguntariam numa entrevista sobre ela.

## O problema

Cada vitrine (Vintém, Talão, Balaio, Prosa) sobe sozinha com `docker compose up`. Juntas, faltavam passos
manuais: subir na ordem certa, cadastrar o Balaio como endpoint de webhook no Vintém, reiniciar o
`orders` com o segredo, e criar dados de exemplo para os painéis não ficarem vazios.

## As partes

- `vitrine/stacks.py`: as quatro vitrines, do que cada uma depende e como saber se está de pé.
  `resolve(["market"])` devolve `pay` e depois `market` (ordenação por dependência, sem repetição). O
  resultado sai sempre na ordem em que `STACKS` declara as vitrines, que é a ordem de subida: o Talão
  (`fiscal`) vem antes do Balaio mesmo em `./demo up market fiscal`. O Balaio não depende do Talão, então
  `./demo up market` não sobe o Talão; só `all` (o padrão) e `fiscal` sobem.
- `vitrine/compose.py`: chama `docker compose --project-directory <repo>`, sempre nomeando o projeto,
  para nunca mexer em containers de outro projeto.
- `vitrine/wiring.py`: cadastra o webhook uma vez. O Vintém mostra o segredo só na criação, então ele
  fica em `.vitrine/state.json` (permissão 0600). Se o endpoint sumiu (volume apagado), cria outro e
  apaga os antigos com a mesma URL, porque o segredo deles se perdeu.
- `vitrine/environment.py`: as variáveis que cada vitrine recebe. O Balaio recebe o segredo do webhook
  e, quando o Prosa sobe junto, `PROSA_WIDGET_URL`, para a loja mostrar o chat de suporte. Quando o
  Talão sobe junto, recebe `TALAO_URL=http://host.docker.internal:8430`, e o serviço de pedidos passa a
  emitir uma nota por vendedor de cada pedido confirmado. Um valor definido por você nunca é trocado.
- `vitrine/seed.py`: dados de exemplo pelas APIs reais (pagamentos, pedidos, entrega com GPS). O
  comprador de exemplo manda um CPF fictício com dígitos verificadores válidos (`529.982.247-25`). No fim,
  o seed consulta o pedido pago com cartão até nenhuma nota estar `PENDING` (até 20 s) e mostra número e
  chave de acesso de cada uma. Sem `invoices` no pedido (Balaio sem `TALAO_URL`) não mostra nada; se o
  prazo acaba, avisa que a nota ainda está sendo emitida, sem falhar.
- `vitrine/journey.py`: a jornada inteira contra as pilhas rodando, em 17 passos: pedido no Balaio com
  Pix, a Ana paga pela carteira do Vintém, pedido confirmado, nota autorizada no Talão, entregador
  retira e manda GPS, rastreio, o copiloto do Prosa diz onde está o pedido e propõe o estorno total, o
  operador confirma, e então cada sistema tem que mostrar o estorno (pagamento `REFUNDED`, saldo da Ana de
  volta, pedido `REFUNDED`, nota `CANCELLED`, pacote cancelado ou marcado para voltar ao vendedor). Cada
  passo depende do anterior, então depois da primeira falha os outros aparecem como `SKIP`. Sai com 0 só
  se todos passam.
- `recording/`: um pacote Node com Playwright que grava a mesma jornada nos apps (vitrine da Balaio,
  app da carteira Vintém, página do pedido, console do Prosa) e monta o GIF do README com ffmpeg. Fica
  fora do `./demo` para o CLI continuar só com a biblioteca padrão do Python (ADR 0003).
- `vitrine/cli.py`: os comandos `up`, `down`, `status`, `seed`, `journey`, `clone`.

## Perguntas de entrevista

- **Por que não um único compose com `include`?** Vintém e Balaio têm serviços com o mesmo nome
  (`postgres`, `kafka`) e o `include` junta tudo num projeto só. Além disso o segredo do webhook só existe
  depois que o Vintém sobe. Ver ADR 0001.
- **Como o script é idempotente?** O estado guarda o id do endpoint e o que já foi semeado; rodar de novo
  não cria endpoint, não recria containers (por isso `--build` é opcional) e não semeia de novo.
- **Por que o seed não falha quando a nota demora?** O Balaio confirma o pedido sem esperar o Talão: a
  nota sai de um consumidor Kafka próprio (`invoicing`) que tenta de novo enquanto o Talão está fora. Nota
  atrasada é o comportamento esperado, não um erro do pedido; o seed só informa.
- **Por que o Talão sobe antes do Balaio, se o Balaio funciona sem ele?** Para a primeira nota sair logo,
  sem esperar as novas tentativas do consumidor. A ordem fica em `STACKS`, não na lista de dependências,
  porque o Talão é opcional para o Balaio.
- **Por que `ingest` roda separado?** `up --wait` trata como falha um container que termina, mesmo com
  código 0, quando ninguém depende dele.
- **Como a jornada lida com um modelo de 7B que nem sempre obedece?** O passo do estorno pede de novo,
  com o id do pagamento e o valor em centavos explícitos; se o modelo ainda não propõe, o passo falha
  mostrando a resposta dele. O teste confere a ação que o Prosa guardou (pagamento, valor, `PENDING`),
  não o texto da resposta.
- **Por que a jornada repõe estoque?** Cada jornada vende um pacote que não volta (o pacote já saiu com o
  entregador quando o estorno acontece). Quando o café acaba, o primeiro passo faz um ajuste de +10 pela
  API de admin do Balaio e diz isso na linha do passo.
- **Por que cada cena da gravação tem sua própria janela?** O Playwright grava um vídeo por página, com
  tamanho fixo. A carteira é um app de celular (390 px) e os outros são web (1280 px); com uma janela por
  cena, cada um aparece no tamanho certo e o ffmpeg centraliza a carteira no quadro.
- **A gravação não esconde a lentidão do modelo?** Corta as esperas pelas respostas do copiloto para
  menos de dois segundos, e o README diz isso. O resto roda em tempo real. O script confere o que cada
  tela mostra, então uma jornada quebrada falha em vez de virar GIF.
