# MyFinance

MyFinance e uma aplicacao web completa para controle financeiro pessoal, criada como produto real e tambem como projeto de portfolio. A ideia e resolver um problema do dia a dia com uma arquitetura de aplicacao profissional: dominio financeiro rico, regras de negocio, dashboards interativos, importacao automatizada de dados, API, WebSocket, autenticacao, Docker e integracao com um microservico de classificacao inteligente de transacoes.

Mais do que um CRUD, este projeto demonstra minha capacidade de transformar uma necessidade pessoal em um sistema robusto, evolutivo e operavel. Ele cobre desde a modelagem do dominio e organizacao do backend ate experiencia de uso, automacoes, integracoes externas, visualizacoes que geram insights e preocupacoes de deploy.

## O que este projeto demonstra

- Modelagem de um dominio financeiro com contas, cartoes, faturas, categorias, parcelamentos, sonhos, emprestimos e investimentos.
- Backend Django organizado por apps, services, forms, views, templates, serializers e comandos de manutencao.
- APIs REST autenticadas com Django REST Framework, JWT, OAuth2 e token de dispositivo.
- Arquitetura ASGI com Django Channels, Redis e WebSocket.
- Integracao entre sistemas por HTTP, incluindo um microservico FastAPI separado que treina modelos por usuario para classificar lançamentos financeiros de acordo com os hábitos e correções do proprio usuário.
- Importacao configuravel de arquivos e notificacoes capturadas automaticamente no celular via Tasker, com revisao supervisionada pelo usuario antes de virar lancamento.
- Dashboards interativos que permitem explorar os dados por mes, ano, categoria, subcategoria, receitas, despesas e investimentos.
- Ambiente conteinerizado com Docker Compose, Nginx, MySQL, Redis e servico de IA.
- Testes Python e JavaScript cobrindo partes criticas do comportamento.

## Destaques tecnicos

- Separacao entre regras de negocio e camada de apresentacao usando services dedicados.
- Usuario customizado e regras de visibilidade por dono, dependente e numero de cartao.
- Configuracoes por usuario para controlar exibicao de dados em graficos e tela inicial.
- Visualizacao analitica pensada para gerar insights: graficos clicaveis, drill-down de categorias para subcategorias e tabelas detalhadas a partir dos pontos de interesse.
- Fluxo de feedback para melhorar a categorizacao automatica e a normalizacao das descricoes dos lancamentos.
- Suporte a operacao local e conteinerizada, com comandos de manutencao e logs rotativos.
- Evolucao incremental: o projeto tem modulos legados preservados e modulos novos, como o app dedicado de investimentos, convivendo na mesma base.

## Funcionalidades entregues

### Controle financeiro

- Lancamentos de entrada e saida com data de lancamento, data de pagamento, conta, cartao, categoria, subcategoria, moeda, observacao e status de efetivacao.
- Despesas a vista, despesas no cartao, receitas, despesas fixas, lancamentos anuais e lancamentos recorrentes.
- Parcelamentos com geracao e acompanhamento de parcelas.
- Busca de lancamentos por descricao e navegacao mensal/anual.
- Configuracao de lancamentos que aparecem na tela inicial por conta, cartao ou numero de cartao.
- Modo "proximo mes", que antecipa a visao mensal a partir de um dia configurado no perfil.

### Contas, cartoes e cadastros base

- Bancos, tipos de conta, contas, bandeiras, cartoes e numeros de cartao.
- Cartoes com dia de fechamento, dia de vencimento, limite, cartao pre-pago e associacao opcional a conta.
- Numeros de cartao com nome, ultimos digitos, visibilidade na tela inicial, usuario dependente e lista de usuarios com permissao de visualizacao.
- Categorias e subcategorias de entrada/saida.
- Configuracao por usuario de quais subcategorias aparecem em graficos mensais e anuais.

### Extratos, faturas e dashboards

- Tela inicial com resumo do mes atual ou do mes antecipado pela configuracao de perfil.
- Consolidacao de receitas, despesas, saldo, gastos em cartao, gastos a vista e despesas fixas.
- Extrato por conta e fatura por cartao.
- Dashboards com filtros de ano/mes e graficos consumidos pelo frontend JavaScript.
- Graficos clicaveis para investigar gastos por categoria e abrir a visao por subcategoria.
- Alternancia entre grafico de barras por categoria e grafico de linha acumulado ao longo do mes.
- Demonstrativo anual com linha temporal e donut clicavel para alternar entre receitas, despesas e investimentos.
- Overview anual para comparar a evolucao entre anos e perceber tendencias de longo prazo.
- Tabelas detalhadas geradas a partir do clique em categorias/subcategorias, ajudando o usuario a sair do insight visual para os lancamentos que explicam aquele numero.
- Configuracoes para ocultar subcategorias especificas de graficos de fluxo de caixa, relatorio anual, barras por categoria e linhas mensais.

### Importacao de transacoes

- Importacao de lancamentos por arquivo.
- Configuracoes reutilizaveis de CSV por usuario.
- Importacao de JSON gerado pelo Tasker, com uma notificacao por linha.
- Mapeamento configuravel de colunas de data, descricao, valor e parcela.
- Suporte a importacao para lancamentos financeiros e movimentacoes de investimento.
- Formatos de parcela automatico, `x/y` e `x-y`.
- Associacao da importacao a conta ou cartao.
- Campos de comparacao configuraveis para auxiliar conciliacao/duplicidade.

### Notificacoes

- Captura automatica de notificacoes bancarias no celular usando Tasker.
- Envio das notificacoes para o MyFinance pela API, mantendo app, titulo, mensagem e data original.
- Importacao supervisionada: o sistema sugere os lancamentos, mas o usuario revisa, ajusta categoria/subcategoria/descricao e escolhe o que sera cadastrado.
- Identificacao automatica do cartao a partir do aplicativo de origem, usuario e ultimos digitos encontrados na mensagem.
- Preferencias por titulo de notificacao, permitindo ativar ou desativar quais tipos entram no fluxo de importacao.
- Comando de manutencao para vincular notificacoes a cartoes existentes.

### Classificacao inteligente

- Cliente HTTP para o microservico `transaction_classifier`, construido com FastAPI e River.
- Modelos separados por usuario, treinados com categorias, subcategorias, historico real de lancamentos e feedbacks de correcao.
- Predicao de categoria e subcategoria com base na descricao do lancamento e, quando disponivel, na categoria informada.
- Sugestao de descricao tratada a partir de correcoes anteriores do usuario, ajudando a padronizar nomes recorrentes como compras, estabelecimentos e notificacoes bancarias.
- Retreinamento por feedback, dando peso maior para correcoes reais feitas pelo usuario.
- Flag administrativa para habilitar/desabilitar a integracao com o classificador.

### Sonhos e metas

- Cadastro de sonhos/objetivos financeiros com valor alvo, data limite, data de conclusao, status e anotacoes.
- Lancamentos associados a sonhos.
- Calculo de valor atual, valor restante e percentual de progresso.
- Parcelas planejadas para cada sonho.

### Emprestimos

- Cadastro de emprestimos com status ativo/finalizado e anotacoes.
- Lancamentos de emprestimo com data, descricao e valor.
- Acompanhamento do saldo a partir dos lancamentos vinculados.

### Investimentos

As funcionalidades de investimento estão concentradas no app `investments`:

- Dashboard de investimentos.
- Corretoras, bancos, exchanges, carteiras e outros brokers.
- Ativos de renda fixa, renda variavel, cripto, moeda e outros.
- Investimentos com ativo, broker, data inicial, vencimento, status e anotacoes.
- Movimentacoes de aporte, resgate, rendimento/provento, atualizacao de valor e custos.
- Quantidade, preco unitario, valor atual e vencimento por movimentacao.
- Carteira padrao e fluxos de aplicar a partir da carteira ou resgatar para a carteira.
- Vinculo opcional entre movimentacao de investimento e lancamento financeiro.

### Usuarios, autenticacao e perfil

- Usuario customizado com `username`, nome, email, foto, permissoes e status.
- Perfil com configuracao de proximo mes e rastreamento de combustivel.
- Login web por sessao.
- API com autenticacao por sessao, JWT, OAuth2 e token de dispositivo.
- Comando interativo para criacao de usuario staff.
- Comando para criar uma aplicacao OAuth2 usada pelo Transaction Classifier.

### API e WebSocket

- API REST em `/api/` usando Django REST Framework.
- Endpoints para categorias, subcategorias, feedbacks de categorizacao, contas, bancos, cartoes, notificacoes, transacoes, investimentos e movimentacoes de investimento.
- JWT em `/api/token/`, refresh em `/api/token/refresh/` e validacao em `/api/validate-token/`.
- Endpoints do classificador em `/api/transaction-classifier/`.
- WebSocket via Django Channels, Redis e ASGI.

## Stack

- Python 3.15.2
- Django 6.1 (mínimo 6.1.3)
- Django REST Framework
- Django Channels, Daphne e Redis
- MySQL como banco principal
- PostgreSQL configurado como banco secundario
- OAuth2 Toolkit e Simple JWT
- Poetry 2.5.2
- JavaScript, CSS e templates Django
- Pytest, pytest-django, Ruff, isort, ESLint e Prettier
- Docker, Docker Compose e Nginx no repositorio de orquestracao

## Decisoes de arquitetura

O MyFinance foi construido para crescer por modulos. O app `statement` concentra o core financeiro, o app `investments` isola a evolucao da carteira de investimentos, o app `login` mantem usuario/perfil/autenticacao e o app `api` expoe os recursos para consumo externo.

As regras de negocio ficam majoritariamente em services, evitando concentrar tudo em views ou forms. Essa escolha deixa os fluxos mais testaveis e facilita reutilizar comportamento entre interface web, API e comandos de manutencao.

O projeto tambem separa a classificacao inteligente em um microservico proprio. Assim, o sistema financeiro continua responsavel pelo dominio e pela persistencia, enquanto o classificador pode evoluir de forma independente.

## Estrutura do Projeto

```text
myfinance/
|-- api/                    # API REST, serializers, views, services e websockets
|-- clients/                # Clientes HTTP para microservicos externos
|-- investments/            # Investimentos, ativos, brokers e movimentacoes
|-- login/                  # Usuario customizado, perfil, login e comandos de auth
|-- myfinance/              # Settings, URLs, WSGI e ASGI
|-- statement/              # Core financeiro, dashboards, carteira, sonhos e emprestimos
|-- tests/                  # Testes Python
|-- package.json            # Ferramentas JS
|-- pyproject.toml          # Dependencias Python e config do Poetry
`-- Makefile                # Comandos de instalacao, execucao e formatacao
```

O ambiente Docker usado para rodar a aplicacao fica em outro repositorio local:

```text
/home/fernando/git/dev/docker_myfinance/
|-- docker-compose.yml
|-- Dockerfile
|-- nginx/
|-- myfinance/              # Copia/checkout do app
`-- transaction_classifier/ # Microservico de classificacao
```

## Variaveis de Ambiente

A aplicacao carrega variaveis via `.env`/ambiente. As principais sao:

```env
SECRET_KEY=
DEBUG=
HOSTS=
CORS_ALLOWED_ORIGINS=
CSRF_TRUSTED_ORIGINS=
ENVIRONMENT=

ALGORITHM=
ACCESS_TOKEN_EXPIRE_MINUTES=
CLIENT_SECRET=

MYSQL_DATABASE=
MYSQL_USER=
MYSQL_PASSWORD=
MYSQL_HOST=
MYSQL_PORT=

POSTGRESQL_DATABASE=
POSTGRESQL_USER=
POSTGRESQL_PASSWORD=
POSTGRESQL_HOST=
POSTGRESQL_PORT=

TRANSACTION_CLASSIFIER_URL=
TRANSACTION_CLASSIFIER_PORT=
```

No repositorio Docker, essas variaveis sao expostas com prefixos como `MYFIN_` e `TRANSACTION_CLASSIFIER_` no `docker-compose.yml`.

## Rodando com Docker

O fluxo principal de execucao fica no repositorio `/home/fernando/git/dev/docker_myfinance`.

1. Garanta que o repositorio `myfinance` esteja disponivel dentro da pasta raiz do Docker, como `./myfinance`.
2. Crie o `.env` do Docker com as variaveis usadas no `docker-compose.yml`.
3. Inclua o host local desejado em `/etc/hosts`, por exemplo:

```text
127.0.0.1 myfinance.com
```

4. Suba os containers:

```bash
docker compose up --build
```

Servicos principais:

- `app-myfin`: Django/ASGI com Daphne.
- `mysql-myfin`: banco MySQL.
- `redis-myfin`: Redis para cache/camadas de canal.
- `nginx-myfin`: proxy HTTPS local, arquivos estaticos e media.
- `transaction-classifier`: microservico de classificacao de transacoes.

Os uploads da galeria aceitam até 10 fotos de 10 MB por envio. Os dois proxies
precisam de `client_max_body_size 110m;` no bloco `server` do MyFinance: em
`docker/nginx/default.conf` e no servidor HTTPS de
`reverse_proxy/nginx-proxy.conf`. O limite inclui margem para o formulário
multipart. Sem essa configuração, o padrão de 1 MB do Nginx pode retornar
`413 Request Entity Too Large` antes de a requisição chegar ao Django.

Após atualizar esses arquivos no servidor, valide e recarregue os proxies:

```bash
docker exec nginx-myfin nginx -t
docker exec nginx-proxy nginx -t
# Execute os comandos abaixo somente se ambas as validações passarem.
docker exec nginx-myfin nginx -s reload
docker exec nginx-proxy nginx -s reload
```

O Nginx publica HTTPS local na porta `81` do host. Em desenvolvimento, acesse:

```text
https://localhost:81
```

ou configure um proxy externo para encaminhar seu dominio local para `https://127.0.0.1:81`.

## Rodando Localmente sem Docker

Pre-requisitos:

- Python 3.15.2
- Poetry 2.5.2
- MySQL acessivel
- Redis acessivel para recursos de WebSocket/cache
- Node.js 26 LTS (26.13.1 ou superior na série 26) e npm para ferramentas JavaScript

Instale as dependencias:

```bash
poetry env use python3.15
poetry install --no-root
npm ci
```

As versões de Python e Node estão registradas em `.python-version` e `.nvmrc`.
O Ruff substitui o Blue, mantendo aspas simples e limite de 120 caracteres.
Os lockfiles registram as versões exatas; use `poetry install --no-root` e
`npm ci` para reproduzir o ambiente.

Configure o `.env` na raiz do projeto com as variaveis listadas acima.

Rode as migracoes e colete estaticos:

```bash
poetry run python manage.py migrate
poetry run python manage.py collectstatic
```

Crie um usuario staff interativamente:

```bash
poetry run python manage.py create_user
```

Suba a aplicacao:

```bash
poetry run daphne -b 0.0.0.0 -p 8765 myfinance.asgi:application
poetry run python manage.py runserver
```

Tambem existem atalhos no `Makefile`:

```bash
make install
make run
make update
make format
make create_oauth_app
```

## Rotas Web Principais

- `/`: lancamentos do mes atual.
- `/login/` e `/logout/`: autenticacao web.
- `/relatorio_financeiro/`: lancamentos, importacoes, configuracoes e dashboards.
- `/relatorio_financeiro/configuracoes/`: cadastros administrativos.
- `/relatorio_financeiro/dashboards/`: dashboards financeiros.
- `/carteira/`: carteira/renda fixa/renda variavel do modulo `statement`.
- `/investimentos/`: dashboard e CRUDs do app `investments`.
- `/emprestimos/`: emprestimos.
- `/sonhos/`: sonhos e parcelas.
- `/usuarios/`: usuarios e perfil.
- `/admin/`: Django Admin.

## API

A API fica em `/api/` e exige usuario autenticado por padrao.

Recursos registrados:

- `/api/categories/`
- `/api/subcategories/`
- `/api/categorization-feedback/`
- `/api/accounts/`
- `/api/banks/`
- `/api/cards/`
- `/api/notifications/`
- `/api/transactions/`
- `/api/transaction-classifier/`
- `/api/investments/`
- `/api/investment-transactions/`

Autenticacao:

```text
POST /api/token/
POST /api/token/refresh/
GET  /api/validate-token/
```

Tambem ha uma collection do Insomnia em:

```text
api/docs/insomnia_collection.json
```

## Transaction Classifier

A integracao com IA usa o cliente em `clients/transaction_classifier/` e conversa com um microservico FastAPI separado, mantido no repositorio `/home/fernando/git/dev/transaction_classifier`.

Esse microservico usa River para aprendizado incremental e trabalha com modelos isolados por usuario. Na pratica, o MyFinance continua sendo o sistema de origem dos dados e o classificador aprende com o historico financeiro daquele usuario: categorias, subcategorias, descricoes de lancamentos e feedbacks de correcao.

Ele possui dois fluxos principais:

- `SubcategoryPredictor`: aprende com subcategorias e lancamentos reais para prever categoria e subcategoria a partir da descricao.
- `DescriptionPredictor`: aprende com feedbacks onde o usuario corrigiu descricoes, criando um historico de padronizacao para sugerir descricoes mais limpas e consistentes.

O servico espera as seguintes variaveis no MyFinance:

```env
TRANSACTION_CLASSIFIER_URL=
TRANSACTION_CLASSIFIER_PORT=
```

Fluxo geral:

1. O usuario cria/importa uma transacao ou importa notificacoes capturadas pelo Tasker.
2. A descricao e enviada ao microservico com o token do usuario.
3. O modelo do usuario retorna categoria, subcategoria e, quando houver confianca, uma descricao sugerida.
4. O usuario revisa a sugestao antes de cadastrar ou corrigir o lancamento.
5. Correcoes geram feedbacks que podem retreinar os modelos e melhorar as proximas sugestoes.

Para integracao OAuth2 do microservico, crie o usuario `transaction-classifier` e rode:

```bash
poetry run python manage.py create_oauth_app
```

## Comandos de Manutencao

```bash
poetry run python manage.py create_user
poetry run python manage.py create_oauth_app
poetry run python manage.py backfill_home_screen
poetry run python manage.py link_notifications_to_cards
```

## Testes e Qualidade

Testes Python:

```bash
poetry run pytest --ds=myfinance.test_settings tests
```

Integração com um MySQL **exclusivo de testes**, sem carregar o `.env`:

```bash
MYFINANCE_TEST_MYSQL_PASSWORD=senha-do-mysql-de-testes \
  poetry run pytest --ds=myfinance.mysql_test_settings tests
```

O servidor deve permitir ao usuário `root` criar o banco `test_myfinance_tests`.
A conexão usa `127.0.0.1:3306`; defina `MYFINANCE_TEST_MYSQL_PORT` para outra porta.
Um teste de duplicatas legadas de e-mail é ignorado no MySQL quando a collation
impede a criação desses registros; esse cenário continua coberto no SQLite.

Testes JavaScript existentes:

```bash
node --test tests/js/*.test.mjs
```

Para executar as duas suítes, use `make test`. Para medir a cobertura Python:

```bash
make coverage
```

O comando gera `coverage.xml` e `htmlcov/index.html`, com linhas e ramificações
não exercitadas. A medição inclui os sete pacotes Python da aplicação, inclusive
arquivos nunca importados pelos testes. Migrações, os arquivos `tests.py` e as
configurações exclusivas de teste ficam fora da medição. O limite mínimo é 95%
no indicador combinado de linhas e ramificações. A CI aplica esse limite na
execução SQLite e publica os relatórios como artefato `python-coverage`;
a suíte MySQL continua independente.

Os roteiros `tests/browser/run_*.py` usam Playwright e são executados
separadamente; não fazem parte do `pytest` nem da CI atual. A cobertura acima
também não mede JavaScript ou templates. Muitos testes JavaScript carregam
código via `vm` ou URLs `data:`, portanto o resumo padrão de cobertura do Node
não representa a cobertura dos arquivos da aplicação.

Formatacao:

```bash
make format
```

O `make format` executa `isort`, `ruff format` e `prettier` nos arquivos JavaScript de `statement/static/js/`.

## Observacoes de Operacao

- O projeto usa `AUTH_USER_MODEL = login.User`; aplique migracoes antes de criar usuarios.
- O Redis configurado em Docker usa o host `redis-myfin` para Channels.
- O Nginx do Docker tambem serve `/static/`, `/media/` e faz upgrade para `/ws/`.
- As configuracoes administrativas sao restritas a usuarios `is_staff`.
- Arquivos enviados e imagens ficam em `MEDIA_ROOT`.
- Logs da aplicacao sao gravados em `logs/myfinance.log` com rotacao diaria.

### Acompanhamento de treinamento da IA

Treino completo e feedback agora retornam `202` com uma tarefa persistida, em vez
de manter a requisição aberta durante o aprendizado. A tela do perfil mostra
etapa, contadores e progresso; recebe eventos no WebSocket privado do usuário e
consulta o estado a cada cinco segundos para recuperar notificações perdidas.
Recarregar a página restaura o acompanhamento. Ausência de sinais por 30 segundos
é mostrada como falta de atualização, sem declarar falha no treinamento.

Cada envio usa um identificador idempotente. Timeouts no aceite mantêm a mesma
tarefa para consulta/reenvio, e uma operação ativa bloqueia novos treinos ou
feedbacks para o mesmo usuário e preditor. Os feedbacks são congelados no início
da tarefa e só são marcados como aprendidos após confirmação do modelo salvo;
feedbacks novos ou ignorados não são marcados por engano. O reset de feedbacks do
treino completo também só acontece após sucesso.

Para ativar esta alteração, atualize **ambos os repositórios**, execute
`poetry run python manage.py migrate` e reinicie o Transaction Classifier com o
lifespan do Uvicorn habilitado. Persista o diretório inteiro `training/model` do
classificador, que agora também contém a fila e os checkpoints. O worker é iniciado
automaticamente pela API. Veja o README do classificador para recuperação após
reinícios e limites da fila local. Nenhum comando de migração deve usar as
configurações de teste ao atualizar a instalação real.

### Login com Google

O login social é opcional e mantém o acesso por usuário e senha. Para habilitar:

1. Instale as dependências atualizadas com `poetry install`.
   No Docker, reconstrua a imagem quando `pyproject.toml` ou `poetry.lock`
   mudar: reiniciar o container recarrega configurações, mas não instala as
   dependências novas. O código de login social exige as versões do lockfile;
   uma imagem antiga pode retornar `unexpected keyword argument: id_key`.
2. Aplique as migrações no ambiente real com `poetry run python manage.py migrate`
   (sem usar configurações de teste).
3. No Google Cloud, configure a tela de consentimento e crie um cliente OAuth
   do tipo **Aplicativo da Web**, com credenciais separadas por ambiente.
4. Cadastre o callback exato `https://SEU_DOMINIO/auth/complete/google-oauth2/`.
   Para desenvolvimento HTTP local, use `http://localhost:8000/auth/complete/google-oauth2/`.
   O endereço deve corresponder ao host, porta e protocolo de acesso.
5. Configure as variáveis e reinicie a aplicação:

```env
SOCIAL_LOGIN_ENABLED=true
GOOGLE_OAUTH2_KEY=
GOOGLE_OAUTH2_SECRET=
```

Em produção, use HTTPS, `SESSION_COOKIE_SECURE=true` e
`CSRF_COOKIE_SECURE=true`. Se houver proxy TLS, revise a configuração existente
`TRUST_HTTPS_PROXY` para que o callback use o protocolo público correto.
Nunca versione as credenciais. Em modo de teste do Google, autorize os usuários
na tela de consentimento antes da homologação.

O primeiro acesso exige e-mail verificado e cria usuário sem senha, sem privilégios
administrativos, e seu perfil. Nome, e-mail e foto locais não são sobrescritos nos
acessos seguintes. A identidade é vinculada pelo identificador estável do Google,
e os tokens do provedor não são persistidos.

Se o e-mail já estiver cadastrado, entre pelo método atual e use **Conectar ou
confirmar conta Google** no perfil. A coincidência de e-mail não vincula contas
automaticamente. Para definir a primeira senha, confirme uma conta Google
conectada e acesse **Alterar Senha** em até cinco minutos. A desconexão do Google
é bloqueada quando ele for o único método de acesso.

Para desativar, defina `SOCIAL_LOGIN_ENABLED=false` e reinicie. Isso oculta os
controles e bloqueia os endpoints sociais, preservando os vínculos no banco.
Contas sem senha precisarão do recurso reativado para voltar a entrar; defina um
método alternativo antes de uma desativação permanente.

Cada usuário também pode ativar ou desativar sua preferência em **Perfil → Login
social**, sem reiniciar a aplicação. O acesso com Google só funciona quando a
configuração global e a preferência do usuário estão ativadas. A preferência
começa ativada para preservar o comportamento das contas existentes e permitir
o cadastro pelo Google.

Desativar bloqueia novos acessos e vinculações pelo Google, preservando os
vínculos e a sessão atual. Para evitar perda de acesso, o usuário precisa ter uma
senha definida antes de desativar. Ele pode entrar com usuário e senha e reativar
a opção posteriormente. A preferência pode ser editada mesmo quando o recurso
estiver indisponível globalmente. A migração `login.0007` adiciona esse campo ao
perfil; aplique-a com `poetry run python manage.py migrate` no ambiente real.

Validação automatizada isolada:

```bash
poetry run pytest tests/security/test_social_login.py --ds=myfinance.test_settings
```

Os testes simulam as respostas HTTP do Google. Antes da liberação, homologue
login, cancelamento e vinculação com credenciais reais no domínio de destino.

## Planos de evolução

- [Recuperação de senha e envio pela Gmail API](docs/plano-recuperacao-senha.md):
  escopo, decisões e pendências da implementação.


### Recuperação de senha

A tela de login oferece **Esqueci minha senha**. Contas ativas com senha local
recebem um link de uso único, válido por 30 minutos. Contas exclusivamente Google
continuam usando a confirmação Google no perfil para definir a primeira senha.

O envio usa a Gmail API e um worker dedicado, `process_password_reset_emails`.
A migração `login.0008` cria a fila. Atualize também o repositório Docker, que
inclui o serviço `password-reset-email`, o repasse das variáveis Gmail e sua
integração com o deploy. JWTs e tokens de dispositivo permanecem válidos;
a recuperação invalida as sessões web antigas.

Veja [Configuração Google e operação da recuperação](docs/recuperacao-senha.md)
para habilitar a API, autorizar a conta remetente com `authorize_gmail`, configurar
as variáveis no Compose e homologar o recebimento. Em desenvolvimento o padrão é
o backend de console; em produção configure `login.email_backend.GmailBackend`.


### Segurança da conta e 2FA

O perfil distingue o e-mail de recuperação das contas Google vinculadas.
Alterações de e-mail exigem confirmação no novo endereço e preservam o anterior
até a conclusão. O usuário pode ativar um autenticador TOTP com códigos de
recuperação de uso único. Login local, Google, Admin, JWT e sessões respeitam a
segunda etapa, e recuperar a senha não desativa o autenticador.

Veja [Identidade e autenticação em duas etapas](docs/identidade-2fa.md) para
configuração, regras de recuperação, automações e publicação. A migração
`login.0009` e a atualização da imagem são necessárias. Configure e preserve
`TWO_FACTOR_ENCRYPTION_KEY` em produção antes de ativar o primeiro autenticador.

## Limites de operações e autenticação

Planos manuais aceitam até 120 parcelas. O cálculo distribui centavos restantes
entre as últimas parcelas, preservando o total. A edição de metadados mantém os
valores de cada parcela. Parcelas recebidas do banco não são recalculadas; não há
alteração automática de dados históricos.

As prévias de importação possuem limites configuráveis no ambiente:

| Variável | Padrão | Significado |
| --- | --- | --- |
| `IMPORT_MAX_BYTES` | `5242880` | Até 5 MiB por arquivo |
| `IMPORT_MAX_ROWS` | `1000` | Linhas por arquivo, validadas antes da classificação |
| `IMPORT_MAX_PREDICTIONS` | `100` | Chamadas reservadas ao classificador; até duas por linha |
| `IMPORT_TIMEOUT_SECONDS` | `20` | Prazo compartilhado entre leitura, linhas e preditores |
| `LOGIN_RATE_WINDOW` | `300` | Janela fixa de login em segundos |
| `LOGIN_ACCOUNT_LIMIT` | `10` | Tentativas por conta na janela, somando web e JWT |
| `LOGIN_IP_LIMIT` | `60` | Tentativas por origem na janela |

Após a quota de classificação, as demais linhas permanecem na prévia para revisão
manual. Arquivos que excedem tamanho, linhas ou prazo são rejeitados sem criar
lançamentos. O prazo é conferido entre operações, com timeouts HTTP ajustados ao
tempo restante; não interrompe à força uma consulta de banco em andamento.

Login excedido retorna 429 e `Retry-After`; cache de proteção indisponível retorna
503 antes de validar senha. Sucesso limpa o contador da conta, preservando o da
origem. Redis deve ser compartilhado entre workers. A aplicação usa `REMOTE_ADDR`
e não confia em headers encaminhados arbitrários; atrás de proxy essa origem
pode ser compartilhada. O proxy TLS externo possui um limite adicional por IP
real do cliente para POST de login/JWT/OAuth, sem limitar GET do formulário.
