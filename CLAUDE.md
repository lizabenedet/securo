# Securo — fork `custom`

Fork de `securo-finance/securo`. O trabalho fica todo na branch **`custom`**,
que é rebaseada sobre as releases do upstream (v0.14.4 → v0.14.5 sem conflito;
v0.14.5 → v0.15.0 com um só, um bloco de `import` no `frontend/src/lib/api.ts`
onde os dois lados acrescentaram nomes; v0.15.0 → v0.15.1 com três, e dois
commits nossos descartados porque o upstream tinha feito o mesmo; v0.15.1 →
v0.16.0 com cinco, todos de "os dois lados acrescentaram no mesmo ponto", e a
migration de cartões colidindo pela segunda vez; v0.16.0 → v0.16.3 com nove,
sem colisão de migration pela primeira vez, mais duas quebras que **nenhum
conflito mostrou** — ver abaixo; v0.16.3 → v0.18.0 com ~25 commits nossos
parando em conflito, outra quebra silenciosa do mesmo tipo, e o serviço
`migrate` novo do upstream, que precisou entrar no `docker-compose.custom.yml`). Instalação e uso geral estão no `README.md`;
este arquivo cobre só o que é específico deste fork.

### Rebase: o que não aparece como conflito

Duas vezes na v0.16.3 o merge saiu limpo e o código, errado. Depois de um
rebase, **não confie na ausência de conflito** — rode as duas suítes inteiras:

- O upstream renomeou uma variável local (`today` → `real_today`, quando pôs
  cada workspace no seu fuso) e nove linhas **nossas**, aplicadas sem
  conflito, seguiram chamando o nome antigo. O relatório de receitas e
  despesas inteiro levantava `NameError`; 17 testes pegaram.
- O merge de uma função que os dois lados mudaram juntou os dois corpos e
  deixou referência a um parâmetro que havia sido renomeado, além de numerar
  dois caminhos como "Path 3". Compilava.
- Na v0.18.0, de novo na mesma função: o upstream acrescentou um caminho
  (Enable Banking) chamando `account_id`, que no fork é `account`. Achado
  pelo `ruff check --select F821 backend/app` — rode-o depois de todo rebase.
- Testes **novos** do upstream acharam defeitos antigos do fork (compra
  pendente dividida com grupo contava inteira). Teste do upstream que afirma
  o contrário de uma regra do fork é ajustado com o porquê na docstring.

> Infraestrutura (host da VPS, usuário SSH, caminhos) **não entra aqui** — este
> arquivo é versionado. Esses dados estão na memória do projeto.

## Estado atual

- No ar: **`v0.25.0-custom.1`** (rebase de 10–11/12/2026 sobre a v0.25.0;
  a UI mostra `v0.25.0+custom.1`), em produção desde 11/12/2026. Produção e
  local em `fork003`. Antes dela, `v0.18.0-custom.1` (10/11).
- Na v0.25.0 os cartões passaram a viver na tabela do upstream
  (`account_cards` + `transactions.card_masked_number`); a página `/cards` do
  fork lê dela, e o "pega-tudo" usa o id da própria conta. A tabela `cards` e a
  coluna `transactions.card_id` ficaram no banco, sem uso. Os cofrinhos seguem
  como aplicações do fork; o quadro de reservados do upstream está escondido.
- Contas **encerradas** contam nos relatórios e, desde a v0.25.0 (#1579,
  #1658 do upstream), também no histórico do patrimônio, nos meses em que
  estavam abertas — aceito por ela, é o do upstream.
- Revisão do banco: `fork002` (coluna `categories.is_fixed`) encadeada sobre a
  head do upstream (`156` na v0.25.0), e `fork003` (nomes dos cartões do fork
  copiados para `account_cards.label`) sobre ela. A `fork001` saiu da cadeia.
- O módulo `cards` em `module_service.py` é travado por lista literal em três
  testes; um rebase que mexa nessa lista pede olhar os três.

### Migrations do fork ficam fora da numeração do upstream

A migration de cartões nasceu `085`, virou `086` quando a v0.15.1 tomou a 085, e
colidiu de novo quando a v0.16.0 trouxe 086–089. Desde 19/09/2026 ela é
**`fork001`** — um id que o upstream nunca vai usar. Na v0.25.0 ela saiu da
cadeia (o upstream criou a própria tabela de cartões) e a primeira do fork
passou a ser a `fork002`. A cada rebase, aponte o `down_revision` da
**primeira** migration do fork para a nova head do upstream (as seguintes
encadeiam nela e não mudam); o
`backend/scripts/check_migration_chain.py` confirma que a cadeia ficou uma linha
só. Migration nova do fork segue `fork004_...`, e assim por diante (o
verificador exige que o nome do arquivo comece pelo id até o primeiro `_`).

#### Reencadear exige `alembic stamp` em todo banco que já existe

Mexer no `down_revision` **não basta** — e o deploy não avisa. O banco guarda só
o marcador atual, a última do fork (hoje `fork003`), que na cadeia nova
continua sendo a head: o
`alembic upgrade head` da partida conclui que não há nada a fazer e **pula em
silêncio** as migrations novas do upstream. O backend sobe, e só quebra quando
alguma tela pede uma coluna que nunca foi criada.

Isso aconteceria na v0.16.3 (sete migrations puladas). Antes do `up -d`, com os
containers do app parados, devolva o marcador para a head **do upstream** que o
banco de fato já rodou:

```bash
$C run --rm --no-deps -T --entrypoint alembic backend current </dev/null   # diz "fork003 (head)"
$C run --rm --no-deps -T --entrypoint alembic backend stamp <head-anterior-do-upstream> </dev/null
```

O `upgrade head` então roda as novas e passa pelas do fork sem recriar nada —
cada uma só cria o que falta (`fork002`, a coluna `is_fixed`; `fork003` só
preenche rótulo de cartão vazio). **Migration nova do fork tem de seguir a mesma regra**, ou este
passo derruba o backend. Desde a v0.18.0 quem roda o `upgrade head` é o
serviço one-shot **`migrate`**: confira `docker logs securo-migrate-1`, uma
linha `Running upgrade` por migration, terminando na última do fork. O backend
só faz `alembic current --check-heads` e não sobe fora da head. Na v0.18.0 o
stamp foi para `096`; na v0.25.0, para `105`.

O `-T </dev/null` importa quando os comandos vão num script por
`ssh ... "bash -s" < script`: sem ele o `compose run` engole o resto do script
(que chega pela entrada padrão) e a sessão termina com o app parado e o
stamp por fazer — aconteceu na v0.25.0.

O `migrate` usa a imagem do *anchor* do `docker-compose.prod.yml`, a oficial;
o nosso `docker-compose.custom.yml` o sobrescreve com a nossa imagem. Serviço
novo do upstream que use a imagem do backend tem de entrar lá também — a
imagem oficial não conhece as migrations do fork.

Vale para **todo** rebase que traga migration do upstream, não só este.

A `fork001` só cria alguma coisa quando a tabela `cards` não existe. Isso
cobre banco novo, mas **não** conserta o marcador de um banco que a rodou com
número antigo: lá o `alembic_version` diz `085` ou `086` querendo dizer
*cards*, e o código novo lê esses números como migrations do upstream que o
banco nunca rodou.

**Todo banco nessa situação precisa de um conserto único** —
`scripts/reconcile-cards-migration.sql`. Ele reconhece o marcador nosso (há
`cards`, mas não há `reconciliation_rules`, a tabela da 086 do upstream),
acrescenta a coluna da 085 do upstream se faltar e volta o marcador para
`085`. O `upgrade head` então roda 086–089 do upstream e passa pela `fork001`
sem recriar nada — nome de cartão digitado pela usuária sobrevive. É
idempotente. Ensaiado em 19/09/2026 num dump da produção: cartões idênticos
linha por linha, painel e contas com os mesmos números da produção.
Substitui o antigo `reconcile-085-collision.sql`.

## Ambiente local

```bash
docker compose up -d              # backend, frontend, db (pgvector/pg16), redis, celery
cd frontend && npm run dev        # front fora do container, se preferir
cd backend && pip install -e ".[dev]" && pytest
```

**Validar o frontend com `npm run build`** — na v0.15.0 virou
`npm run typecheck && vite build`, com o TypeScript 7 nativo e o Vite 8. Nunca
validar com `tsc --noEmit`: o `--noEmit` não pega os mesmos erros e já deixou
uma imagem quebrar. Depois de um rebase, rode `npm ci` antes do build — a
v0.15.0 trocou a versão de quase toda a cadeia. `pytest` rodado *dentro* do container produz ~55 falhas de ambiente
(`AGENTS_ENABLED=false`, OIDC do compose) — são ruído, não regressão. Rodado no
venv local (`backend/.venv`) **com `PYTHONUTF8=1`** (sem ele um teste
estrutural do upstream quebra lendo arquivos em cp1252), fecha em
**6.250 passando** com **duas** falhas,
as duas do módulo de faturamento, que não usamos, em `test_invoice_document.py`
(`test_a_line_taller_than_a_page_still_finishes` e, desde a v0.16.2,
`TestPageStructure::test_the_schedule_amount_header_sits_over_its_amounts`),
mais `test_get_transactions_default_window_is_90_days_inclusive` (Enable
Banking) **depois das 21h**, que compara com a data UTC.
Rota nova do fork entra na baseline do contrato da API:
`UPDATE_API_CONTRACT=1 pytest tests/api_contract -n 0`, e rota que usa
`to_char()` vai para `POSTGRES_ONLY` em `tests/api_contract/cases.py`.
Não são nossas: o arquivo sob teste, o teste, o `conftest.py` e o
`pyproject.toml` são idênticos aos do upstream — vale conferir isso com
`git diff v<tag> custom --` antes de caçar causa aqui.

No frontend, `npx vitest run` fecha em **1.325/1.330**: três falham por
locale do Windows (nome de mês em inglês em `relative-time`, número em
formato inglês em `proposal-card` e `account-detail-running-balance` —
conferido em 10/11 que falham igual numa cópia limpa da v0.18.0). Rodando em
paralelo, `invoice-schedules`, `register` e `products` às vezes estouram o
limite de 5 s — passam sozinhos, é lentidão da máquina, não regressão.

As 14 falhas do faturamento que só apareciam **depois das 21h** — ele calculava
"hoje" em UTC e virava o dia antes do resto do app — **acabaram na v0.15.1**,
que prendeu essa suíte a um relógio próprio.

## Commits

Mensagens em **inglês**, no estilo Conventional Commits do upstream
(`feat(reports): ...`, `fix(calendar): ...`), mesmo quando a conversa é em
português.

## Publicar uma versão

Build **sempre na máquina local** — a VPS tem 964 MB de RAM e o `vite build`
estoura lá.

```bash
git push origin custom
bash scripts/release-custom.sh v0.14.5-custom.N     # builda, marca e empurra para o GHCR
```

O `N` incrementa a cada release do fork. A tag da imagem usa `-custom.N`, mas a
versão exibida na UI usa **`+custom.N`** — o script converte. Em SemVer,
`-custom.N` é pré-lançamento, e o app acenderia sozinho um aviso de update
apontando para a versão que já está rodando.

## Deploy

Na VPS, sempre com os **três** arquivos de compose — sem o `vps.yml` o Caddy
sai (o HTTPS cai) e o celery volta a `--concurrency=2`, que estoura a RAM:

```bash
git fetch origin && git reset --hard origin/custom
# grave SECURO_TAG=<tag> no .env — não use só `export`, ou um `up -d` futuro
# rebaixa a versão em silêncio (já aconteceu)
# rebase que trouxe migration do upstream: stamp antes do up -d (ver acima)
# na VPS o backend leva mais que o healthcheck tolera para ficar healthy na
# primeira partida; o `up -d` desiste e deixa frontend e Caddy parados (o site
# cai). Confira o `ps` e rode o `up -d` de novo — na v0.18.0 foi preciso.
# Na v0.25.0 a primeira partida levou ~10 minutos (o servidor em swap só
# para importar o app): espere o backend ficar healthy antes do segundo up -d.
# Desde a v0.25.0 o compose já põe 127.0.0.1 na porta do backend: no .env,
# BACKEND_PORT é só o número (8000); com "127.0.0.1:8000" o compose recusa.
docker compose -f docker-compose.prod.yml -f docker-compose.custom.yml -f docker-compose.vps.yml pull
docker compose -f docker-compose.prod.yml -f docker-compose.custom.yml -f docker-compose.vps.yml up -d
```

O conserto da migration de cartões **já foi aplicado** na produção e no local em
19/09/2026 — um deploy normal não precisa mais dele. Ele só volta a ser
necessário se aparecer um banco que ainda marca `085` ou `086` para os cartões
(um dump antigo restaurado, por exemplo). Como é na partida que o backend roda o
`alembic upgrade head`, o conserto vem antes de ele subir. Entre o `pull`
e o `up -d`:

```bash
C="docker compose -f docker-compose.prod.yml -f docker-compose.custom.yml -f docker-compose.vps.yml"
$C stop backend celery-worker celery-beat
docker exec securo-db-1 pg_dump -U postgres -d securo --clean --if-exists > ~/securo-pre-fork001-$(date +%F).dump
docker exec -i securo-db-1 psql -U postgres -d securo -v ON_ERROR_STOP=1 < scripts/reconcile-cards-migration.sql
$C up -d
```

Espere o `NOTICE` dizendo que o marcador foi para 085 e, no log do backend, as
linhas `Running upgrade 085 -> 086` … `089 -> fork001`. Rodar o conserto de novo
num banco já acertado só diz que não há nada a mover.

## Banco de dados

**A produção é a fonte de verdade dos dados.** É lá que a sincronização entra e
onde as edições pela tela são feitas — em 01/09/2026 a produção tinha 250
categorizações, uma categoria nova e 12 lançamentos que o banco local não tinha.
A direção padrão é **produção → local**; o local é cópia de trabalho, para
experimentar e para conferir uma correção antes de aplicá-la.

Isto **inverteu** a regra anterior ("o banco local manda"), que valia enquanto as
correções em massa eram feitas aqui e empurradas para lá. Restaurar o local por
cima da produção hoje apagaria trabalho feito na tela.

### Correção pontual (o caminho normal)

Poucas linhas — recategorizar, desparear, marcar ignorado — vão **direto na
produção**, por SQL, sem parar nada:

1. backup antes: `docker exec securo-db-1 pg_dump -U postgres -d securo
   --clean --if-exists > ~/securo-pre-<motivo>-<data>.dump`
2. rodar o `UPDATE`/`DELETE` dentro de `BEGIN; ... COMMIT;`, imprimindo antes o
   que vai mudar
3. conferir o efeito e repetir o mesmo comando no local, para os dois não
   divergirem

É preferível ao restore: não derruba o app e não atropela o que sincronizou no
meio do caminho.

### Trazer a produção para o local

```bash
ssh <vps> "docker exec securo-db-1 pg_dump -U postgres -d securo --clean --if-exists" > prod-<data>.sql
docker compose up -d db
docker exec securo-db-1 pg_dump -U postgres -d securo --clean --if-exists > local-antes-<data>.sql  # rede de segurança
docker exec -i securo-db-1 psql -U postgres -d securo < prod-<data>.sql
```

Os dumps **não** podem ficar no repositório — o `.gitignore` não cobre `.sql`
nem `.dump`. Ficam em `Documents/Projects/securo-dumps/`, fora da árvore.

### Restore por cima da produção (excepcional)

Só quando a mudança é grande demais para SQL pontual, e **só depois** de
atualizar o local a partir da produção — senão descarta o que foi feito na tela:

1. dump da produção como rede de segurança (`pg_dump > backup-pre-<motivo>.sql`)
2. parar `backend`, `celery-worker` e `celery-beat`
3. `psql -U postgres -d securo < dump.sql` (o `pg_dump` já sai com
   `--clean --if-exists`)
4. `up -d` com os três compose files

Um restore descarta o que a sincronização trouxer para a produção nesse
intervalo; lançamentos vindos do provider voltam sozinhos no próximo sync,
porque o pareamento é pela `external_id` — mas edição feita na tela (categoria,
ignorar, desparear) não volta.
