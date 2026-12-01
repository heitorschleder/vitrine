# Como funciona

Guia de estudo: o que cada parte faz, por que foi feita assim e o que perguntariam numa entrevista sobre ela.

## O problema

Cada vitrine (Vintém, Balaio, Prosa) sobe sozinha com `docker compose up`. Juntas, faltavam passos
manuais: subir na ordem certa, cadastrar o Balaio como endpoint de webhook no Vintém, reiniciar o
`orders` com o segredo, e criar dados de exemplo para os painéis não ficarem vazios.

## As partes

- `vitrine/stacks.py`: as três vitrines, do que cada uma depende e como saber se está de pé.
  `resolve(["market"])` devolve `pay` e depois `market` (ordenação por dependência, sem repetição).
- `vitrine/compose.py`: chama `docker compose --project-directory <repo>`, sempre nomeando o projeto,
  para nunca mexer em containers de outro projeto.
- `vitrine/wiring.py`: cadastra o webhook uma vez. O Vintém mostra o segredo só na criação, então ele
  fica em `.vitrine/state.json` (permissão 0600). Se o endpoint sumiu (volume apagado), cria outro e
  apaga os antigos com a mesma URL, porque o segredo deles se perdeu.
- `vitrine/environment.py`: as variáveis que cada vitrine recebe. O Balaio recebe o segredo do webhook
  e, quando o Prosa sobe junto, `PROSA_WIDGET_URL`, para a loja mostrar o chat de suporte. Um valor
  definido por você nunca é trocado.
- `vitrine/seed.py`: dados de exemplo pelas APIs reais (pagamentos, pedidos, entrega com GPS).
- `vitrine/cli.py`: os comandos `up`, `down`, `status`, `seed`, `clone`.

## Perguntas de entrevista

- **Por que não um único compose com `include`?** Vintém e Balaio têm serviços com o mesmo nome
  (`postgres`, `kafka`) e o `include` junta tudo num projeto só. Além disso o segredo do webhook só existe
  depois que o Vintém sobe. Ver ADR 0001.
- **Como o script é idempotente?** O estado guarda o id do endpoint e o que já foi semeado; rodar de novo
  não cria endpoint, não recria containers (por isso `--build` é opcional) e não semeia de novo.
- **Por que `ingest` roda separado?** `up --wait` trata como falha um container que termina, mesmo com
  código 0, quando ninguém depende dele.
