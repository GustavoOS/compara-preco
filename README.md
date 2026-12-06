# Compara Preço

Aplicativo de terminal em português para acompanhar preços na Magalu, Mercado
Livre, Amazon, Netshoes e Centauro. Ele usa Selenium para consultar os preços,
salva o histórico no SQLite e envia alertas por webhook do Discord quando o
preço chega ao valor desejado ou sobe para pelo menos 10% acima dele.

## Requisitos

- [uv](https://docs.astral.sh/uv/)
- Python 3.14 (selecionado pelo projeto via `.python-version`)
- Firefox instalado e disponível para o Selenium

Recomenda-se usar o ambiente virtual gerenciado pelo `uv`. Os comandos `uv sync`
e `uv run` criam e usam automaticamente o ambiente local `.venv`, sem precisar
ativá-lo manualmente.

## Instalação e execução

Na raiz do projeto:

```sh
uv sync --dev
uv run compara-preco
```

O banco padrão é `compara-preco.sqlite3` no diretório atual. Defina
`COMPARA_PRECO_DB` para usar outro caminho. As migrações Alembic são aplicadas
automaticamente ao iniciar. Para executá-las manualmente no banco padrão:

```sh
uv run alembic upgrade head
```

## Acompanhamento e agendamento

Cadastre um produto com nome, preço desejado no formato brasileiro (por exemplo,
`299,90`) e um ou mais links de produto, um por linha. Parâmetros de rastreamento
e fragmentos são removidos dos links. Depois, é possível adicionar outros links,
alterar o preço desejado ou remover o produto junto com seu histórico.

### Configurar o Discord

O aplicativo precisa da URL de um webhook e do nome do canal para exibição. Não
é necessário criar um bot nem informar token de usuário.

1. No Discord, abra o servidor e o canal onde deseja receber os alertas.
2. Abra **Editar canal → Integrações → Webhooks** e escolha **Novo webhook**
   (ou **Criar webhook**).
3. Dê um nome ao webhook, confirme que ele está associado ao canal desejado e
   use **Copiar URL do webhook**.
4. No Compara Preço, abra **Configurações do Discord**. Cole a URL copiada em
   **URL do webhook HTTPS** e informe em **Nome do canal** o nome do canal,
   por exemplo `alertas-de-preco` (o `#` é opcional).
5. Salve as configurações antes de cadastrar produtos.

O webhook é uma credencial secreta: qualquer pessoa com a URL pode publicar no
canal associado. Não a compartilhe nem a publique; se vazar, remova ou regenere
o webhook pelas configurações de Integrações do canal. Essas configurações ficam
salvas no banco local e podem ser alteradas a qualquer momento. A conta precisa
ter permissão para gerenciar webhooks no servidor; se a opção não aparecer,
peça a um administrador para criar o webhook e compartilhar a URL em particular.

A consulta pode ser iniciada manualmente ou configurada com uma expressão cron
de cinco campos, usando o horário local. O agendamento salvo é executado somente
enquanto o programa estiver aberto; ao reabrir, a frequência é carregada e
retomada. Há apenas um agendamento ativo por vez: salvar uma nova frequência
substitui a anterior. Cancelar consultas automáticas mantém produtos e histórico.

Cada consulta bem-sucedida é salva no SQLite com horário de extração. O programa
usa um navegador headless isolado por loja; consulta os links de cada loja em
sequência e processa lojas diferentes em paralelo.

## Logs

O aplicativo grava logs em `compara-preco.log`, normalmente no diretório atual.
Se `COMPARA_PRECO_DB` apontar para outro caminho, o log padrão fica no mesmo
diretório do banco. Para escolher outro arquivo, defina `COMPARA_PRECO_LOG_FILE`
antes de iniciar. Por exemplo:

```sh
COMPARA_PRECO_LOG_FILE="$HOME/compara-preco/logs/app.log" uv run compara-preco
```

Cada linha inclui data e hora, nível (`INFO`, `WARNING` ou `ERROR`), origem e
mensagem. Abra o arquivo com um editor de texto ou acompanhe novas mensagens no
terminal com `tail -f compara-preco.log` (substitua pelo caminho configurado, se
necessário). O arquivo é rotacionado automaticamente ao atingir 5 MiB e até três
arquivos antigos são mantidos, com sufixos como `.1`.

Para obter mais detalhes, configure `COMPARA_PRECO_LOG_LEVEL=DEBUG`; os valores
aceitos são `DEBUG`, `INFO`, `WARNING`, `ERROR` e `CRITICAL`. Exemplo:

```sh
COMPARA_PRECO_LOG_LEVEL=DEBUG uv run compara-preco
```

## Discord e histórico

Os alertas são enviados uma vez quando cada link de loja entra em uma destas
faixas: no preço desejado ou abaixo, ou acima do desejado até o limite inclusivo
de 10%. Podem se repetir se o preço sair da faixa e cruzar o limite novamente.
Alterar o preço desejado reinicia o estado dos alertas.

A TUI permite exportar sob demanda o histórico de todos os links para CSV, com
uma linha para cada preço e horário de consulta. O caminho é escolhido na
interface e arquivos existentes não são sobrescritos.

## Testes

Execute toda a suíte:

```sh
uv run pytest
```

Para rodar somente os testes do rastreador:

```sh
uv run pytest tests/test_tracker.py
```

## API Python

Os casos de uso podem ser usados sem a interface Textual:

```python
from compara_preco.composition import build_database_adapters

app = build_database_adapters("compara-preco.sqlite3")
app.register_product.register("Tênis", "299,90", ["https://www.netshoes.com.br/p/..."])
app.run_price_check()
app.export_price_history.export("historico.csv")
```

Cadastro e edição de produtos, configurações do Discord, histórico e
agendamento também estão disponíveis por casos de uso independentes.
