# Compara Preço

Aplicativo de terminal em português para acompanhar preços na Magalu, Mercado
Livre, Amazon, Netshoes e Centauro. Ele reutiliza os seletores e extratores
Selenium do projeto, gerencia o esquema com SQLAlchemy e migrações Alembic, salva
cada consulta bem-sucedida no SQLite com seu horário de extração e envia
alertas via webhook do Discord quando o preço chega ao valor desejado ou sobe
para pelo menos 10% acima dele.

## Run

Instale o projeto com [uv](https://docs.astral.sh/uv/), disponibilize o Firefox
para o Selenium e inicie o aplicativo:

```sh
uv sync
uv run compara-preco
```

O banco padrão é `compara-preco.sqlite3` no diretório atual. Defina
`COMPARA_PRECO_DB` para usar outro caminho. O campo cron aceita expressões
padrão de cinco campos e usa o horário local; o valor fica salvo no SQLite. Um
worker de fundo é iniciado automaticamente e mantém as consultas agendadas
mesmo depois de fechar a TUI. A consulta também pode ser iniciada manualmente
pela tela inicial. O worker mantém um navegador headless isolado por loja e
consulta os links daquela loja em sequência; lojas diferentes são consultadas
em paralelo. Na tela de agendamento, “Cancelar consultas automáticas” remove o
cron ativo sem excluir produtos ou histórico; consultas manuais continuam
disponíveis.

As migrações Alembic são aplicadas automaticamente ao iniciar o aplicativo.
Para executar a revisão manualmente no banco padrão, use
`uv run alembic upgrade head`.

Cadastre um produto com nome, preço desejado no formato brasileiro (por
exemplo, `299,90`) e um ou mais links de produto (um por linha). Parâmetros de
rastreamento e fragmentos são removidos dos links. Depois, é possível adicionar
outros links ao produto, alterar o preço desejado ou remover o produto junto
com seu histórico de preços.

Antes do primeiro cadastro, informe e salve a URL do webhook e o nome do canal
do Discord pela TUI. Essas configurações ficam no banco e podem ser alteradas
na mesma seção a qualquer momento. A TUI também permite exportar sob demanda o
histórico de todos os links para CSV, com uma linha para cada preço e horário de
consulta; escolha o caminho do arquivo na interface. Arquivos existentes não
são sobrescritos.

A tela inicial separa as ações de cadastro, listagem de produtos e preços por
loja, edição/exclusão, configurações do Discord, agendamento e exportação CSV.
Na listagem, selecione um produto para ver os preços atuais por loja; as ações
de editar, parar o acompanhamento e excluir ficam nessa tela. Parar o
acompanhamento remove permanentemente o produto, links, preços e alertas do
banco após confirmação. Links mantidos durante a edição preservam o histórico.

Os alertas do Discord são enviados uma vez quando cada link de loja entra em
uma faixa de preço: no preço desejado ou abaixo, ou acima do desejado até o
limite inclusivo de 10%. Podem se repetir se o preço sair da faixa e cruzar o
limite novamente. Alterar o preço desejado reinicia o estado dos alertas.

## Verify

```sh
uv run pytest tests/test_tracker.py
```

## Reusable Python API

Application use cases are available independently from Textual and can be wired
to the SQLAlchemy adapter:

```python
from compara_preco.composition import build_database_adapters

app = build_database_adapters("compara-preco.sqlite3")
app.register_product.register("Tênis", "299,90", ["https://www.netshoes.com.br/p/..."])
app.run_price_check()
app.export_price_history.export("historico.csv")
```

Product update/deletion, Discord configuration, history, and schedule
operations are exposed as independent use cases. Selenium extraction, SQLite
persistence, Textual UI and the detached scheduler stay as separate adapters
around them.
