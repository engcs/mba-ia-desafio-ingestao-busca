# Ingestão e Busca Semântica com LangChain e Postgres

## Objetivo

Você deve entregar um software capaz de:

- Ingestão: Ler um arquivo PDF e salvar suas informações em um banco de dados PostgreSQL com extensão pgVector.
- Busca: Permitir que o usuário faça perguntas via linha de comando (CLI) e receba respostas baseadas apenas no conteúdo do PDF.

## Exemplo no CLI

Faça sua pergunta:

```
PERGUNTA: Qual o faturamento da Empresa SuperTechIABrazil?
RESPOSTA: O faturamento foi de 10 milhões de reais.

---

Perguntas fora do contexto:

PERGUNTA: Quantos clientes temos em 2024?
RESPOSTA: Não tenho informações necessárias para responder sua pergunta.
```

## Tecnologias obrigatórias

- Linguagem: Python
- Framework: LangChain
- Banco de dados: PostgreSQL + pgVector
- Execução do banco de dados: Docker & Docker Compose (docker-compose fornecido no repositório de exemplo)

## Pacotes recomendados

- Split: `from langchain_text_splitters import RecursiveCharacterTextSplitter`
- Embeddings (OpenAI): `from langchain_openai import OpenAIEmbeddings`
- Embeddings (Gemini): `from langchain_google_genai import GoogleGenerativeAIEmbeddings`
- PDF: `from langchain_community.document_loaders import PyPDFLoader`
- Ingestão: `from langchain_postgres import PGVector`
- Busca: `similarity_search_with_score(query, k=10)`

## OpenAI

- Crie uma API Key da OpenAI.
- Você vai precisar de um modelo de embeddings e de um modelo de LLM para responder. Consulte a documentação oficial da OpenAI para ver os modelos disponíveis.

## Gemini

- Crie uma chave da API do Gemini no [Google AI Studio](https://aistudio.google.com/apikey).
- Você vai precisar de um modelo de embeddings e de um modelo de LLM para responder. Consulte a documentação oficial do Google para ver os modelos disponíveis.

Os limites e os modelos disponíveis na faixa gratuita podem mudar. Consulte a [documentação de preços do Gemini API](https://ai.google.dev/gemini-api/docs/pricing) antes de usar.

## Escolha dos modelos

Este desafio não fixa modelos. Nomes e versões mudam com frequência e alguns são descontinuados, então faz parte do desafio consultar a documentação oficial do provedor que você escolher, ver quais modelos estão disponíveis no momento e selecionar os que atendem ao objetivo. Para o volume deste desafio, os modelos mais leves e baratos de cada provedor são suficientes.

### Seleção atual deste projeto

Este projeto utilizará:

- **LLM:** `gemini-3.5-flash-lite`
- **Embeddings:** `gemini-embedding-001`

Na documentação consultada, os dois modelos têm uso disponível na faixa gratuita. Isso está sujeito aos limites, à disponibilidade e às condições vigentes para o projeto Google Cloud associado à chave; não representa uso ilimitado nem uma garantia permanente de gratuidade. Consulte os [preços e limites atuais](https://ai.google.dev/gemini-api/docs/pricing), a página do modelo de [embeddings](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-001) e as [condições do serviço](https://ai.google.dev/gemini-api/docs/terms).

**Privacidade:** segundo a documentação do Google, o conteúdo enviado na faixa gratuita pode ser usado para melhorar os produtos do Google. Não envie documentos confidenciais nessa modalidade sem antes avaliar as condições aplicáveis. A documentação de preços diferencia esse tratamento na faixa paga.

A collection deve conter vetores de um único modelo e espaço semântico. Se trocar o modelo de embeddings, recrie somente a collection dedicada e faça a ingestão completa novamente, mesmo que a dimensão dos vetores seja igual: dimensões iguais não tornam compatíveis espaços de modelos diferentes. Não apague o volume inteiro do banco para reingerir o PDF.

### Adaptador de embeddings

`src/embeddings.py` implementa a interface `Embeddings` do LangChain por composição com `GoogleGenerativeAIEmbeddings`. O adaptador lê `GOOGLE_EMBEDDING_MODEL`, solicita 1.536 dimensões e usa `RETRIEVAL_DOCUMENT` para textos e `RETRIEVAL_QUERY` para consultas. Ele valida as saídas e aplica normalização L2 local. No modo supervisionado, `src/ingest.py` limita o envio pela estimativa de tokens em uma janela móvel, configurável por `GOOGLE_EMBEDDING_TPM_LIMIT` (padrão: 25.000 por minuto); a estimativa não é uma contagem exata do Google. Após validar todos os vetores, o modo grava chunks, metadados e embeddings em JSON com timestamp UTC em `ingest/`; cada execução cria um snapshot distinto, preservado para estudo e versionamento. O contrato e os limites estão nos [contratos de dados e operação](docs/contratos/README.md).

**Validação em 2026-12-02:** 17 testes unitários aprovados e integração real com quatro textos sintéticos e uma consulta aprovada quanto à integridade vetorial e ao ranking semântico preliminar. D1 e D4 ficaram acima de D2 e D3. Essa verificação não usou PDF, PostgreSQL ou chat e não significa que o fluxo RAG esteja funcional. Consulte o [relatório de validação](docs/validacoes/embeddings-gemini-2026-12-02.md) para as métricas e os resultados completos.

Para executar novamente os testes unitários sem chamadas à API:

```console
uv run --locked python -m unittest discover -s tests -v
```

## Requisitos

### 1. Ingestão do PDF

- O PDF deve ser dividido em chunks de 1000 caracteres com overlap de 150.
- Cada chunk deve ser convertido em embedding.
- Os vetores devem ser armazenados no banco de dados PostgreSQL com pgVector.

### 2. Consulta via CLI

Criar um script Python para simular um chat no terminal.

Passos ao receber uma pergunta:

- Vetorizar a pergunta.
- Buscar os 10 resultados mais relevantes (k=10) no banco vetorial.
- Montar o prompt e chamar a LLM.
- Retornar a resposta ao usuário.

Prompt a ser utilizado:

```
CONTEXTO:
{resultados concatenados do banco de dados}

REGRAS:
- Responda somente com base no CONTEXTO.
- Se a informação não estiver explicitamente no CONTEXTO, responda:
  "Não tenho informações necessárias para responder sua pergunta."
- Nunca invente ou use conhecimento externo.
- Nunca produza opiniões ou interpretações além do que está escrito.

EXEMPLOS DE PERGUNTAS FORA DO CONTEXTO:
Pergunta: "Qual é a capital da França?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

Pergunta: "Quantos clientes temos em 2024?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

Pergunta: "Você acha isso bom ou ruim?"
Resposta: "Não tenho informações necessárias para responder sua pergunta."

PERGUNTA DO USUÁRIO:
{pergunta do usuário}

RESPONDA A "PERGUNTA DO USUÁRIO"
```

## Estrutura obrigatória do projeto

Faça um fork do repositório para utilizar a estrutura abaixo: https://github.com/devfullcycle/mba-ia-desafio-ingestao-busca

```
├── docker-compose.yml
├── .python-version       # Python 3.11.14
├── pyproject.toml        # Projeto e dependências diretas
├── uv.lock               # Versões resolvidas e fixadas
├── requirements.txt      # Export gerado do uv.lock
├── .env.example          # Template das variáveis de ambiente
├── src/
│   ├── ingest.py         # Script de ingestão do PDF
│   ├── search.py         # Script de busca
│   ├── chat.py           # CLI para interação com usuário
├── document.pdf          # PDF para ingestão
└── README.md             # Instruções de execução
```

## Configuração do ambiente Python

O fluxo recomendado é usar **uv**. O projeto usa Python 3.11.14, indicado em `.python-version`; as dependências diretas estão declaradas em `pyproject.toml` e todas as versões resolvidas estão fixadas em `uv.lock`.

### Recomendado — uv

Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/). Na raiz do projeto, instale a versão de Python definida e sincronize o ambiente:

```powershell
uv python install 3.11.14
uv sync --locked
```

`uv sync --locked` cria e atualiza `.venv` usando as versões do lockfile e falha se `pyproject.toml` e `uv.lock` estiverem dessincronizados. Execute os scripts com `uv run --locked`, sem ativar o ambiente virtual.

### Alternativa — pip e venv

`requirements.txt` é exportado do `uv.lock`, então pode ser usado como alternativa com pip. Não edite esse arquivo manualmente. Com Python 3.11.14 instalado, crie e ative o ambiente e instale as dependências:

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

No Linux/macOS, use:

```bash
python3.11 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

Ao alterar dependências, atualize o lockfile e regenere `requirements.txt`:

```console
uv lock
uv export --locked --format requirements.txt --no-emit-project --output-file requirements.txt
```

## Configuração do `.env`

Crie o arquivo local a partir do template:

```powershell
Copy-Item .env.example .env
```

O modo de inspeção e a prévia local exigem somente `PDF_PATH`, que pode ser definido no ambiente ou no `.env`; não chamam Gemini nem acessam PostgreSQL. O modo `--supervised` também exige `GOOGLE_API_KEY` e `GOOGLE_EMBEDDING_MODEL`, mas não exige configuração do banco: após a aprovação, envia os chunks ao Gemini e grava os vetores validados num JSON timestampado em `ingest/`. O snapshot pode ser persistido depois com `--persist-snapshot`, sem repetir a chamada ao Gemini. `GOOGLE_EMBEDDING_TPM_LIMIT` configura o teto local de tokens estimados por minuto e assume 25.000 quando omitido. Para o PostgreSQL local do Compose, a URL usa `127.0.0.1:5434`; ajuste a senha somente no `.env` local e configure `PG_VECTOR_COLLECTION_NAME` com a collection dedicada do projeto. `GOOGLE_LLM_MODEL` será necessário para o chat. Não versione o `.env` nem compartilhe chaves de API. O `.gitignore` já exclui esse arquivo.

`GOOGLE_EMBEDDING_MODEL` já é carregada pelo adaptador compartilhado. `GOOGLE_EMBEDDING_TPM_LIMIT` é opcional e deve ser configurada abaixo da cota TPM disponível no projeto. A configuração `GOOGLE_LLM_MODEL` ainda deverá ser carregada e usada quando o chat for implementado.

## Ordem de execução

1. Configure `PDF_PATH` para apontar a um PDF local.

2. Execute a inspeção — não é necessário iniciar Docker nem configurar serviços externos:

   ```console
   uv run --locked python src/ingest.py
   ```

   Com a alternativa pip e o ambiente ativado, use `python src/ingest.py`.

   O comando executa o **modo de inspeção**: carrega as páginas com `PyPDFLoader`, valida que os metadados `page` preservam a ordem base zero e que páginas com texto têm `source`. Páginas vazias são listadas em numeração humana (base um); PDF sem texto utilizável é rejeitado. A extração é salva em `ingest/` como Markdown UTF-8, com título por página e texto literal em blocos; por exemplo, `document.pdf` gera `ingest/document.md`. A cada execução, o conteúdo do arquivo é comparado com o Markdown da extração atual: conteúdo idêntico é reutilizado e conteúdo divergente não é sobrescrito. O modo informa contagens e o caminho do Markdown validado e encerra sem fragmentar, chamar Gemini ou acessar PostgreSQL. Não há OCR para PDFs digitalizados.

3. Para revisar os chunks, execute a prévia local:

   ```console
   uv run --locked python src/ingest.py --preview-chunks
   ```

   Com a alternativa pip e o ambiente ativado, use `python src/ingest.py --preview-chunks`. O comando exige somente `PDF_PATH`, reutiliza a inspeção e grava `ingest/<nome>.chunks.md`. O relatório mostra o conteúdo integral de cada chunk, sua página, índice, intervalo de caracteres na página e overlap observado. Também valida limites, metadados, offsets e cobertura do texto não branco. Não chama Gemini nem acessa o PostgreSQL. Se o relatório já existir com conteúdo diferente, a execução falha sem sobrescrevê-lo.

   O relatório repete o texto do PDF e as áreas de overlap. Revise o conteúdo antes de versioná-lo. O cabeçalho e os metadados de apresentação não fazem parte do texto destinado aos embeddings.

   Para exercitar a aprovação sem rede ou banco, use a simulação:

   ```console
   uv run --locked python src/ingest.py --simulate-supervised
   ```

   O comando apresenta os caminhos dos dois relatórios e solicita confirmação `[S/N]` em terminal interativo. Ao responder `S` (ou `s`), entrega os textos dos mesmos chunks validados a um provedor fictício local, que retorna vetores sem significado semântico apenas em memória. `N` ou `n` recusa e interrompe a simulação; outras respostas são informadas como inválidas e a pergunta é repetida. Cancelamento ou execução não interativa também interrompem a simulação. Nenhum embedding Gemini é gerado e nada é salvo no banco. Com pip e o ambiente ativado, use `python src/ingest.py --simulate-supervised`.

   Para gerar embeddings reais em memória, execute o modo supervisionado:

   ```console
   uv run --locked python src/ingest.py --supervised
   ```

   O comando valida o PDF e as configurações do Gemini, gera a prévia, mostra a estimativa local de tokens e o orçamento por minuto e exige revisão humana em terminal interativo. A confirmação mostra que **todos os chunks validados** serão enviados ao Google Gemini, respeitando o orçamento configurado e aguardando quando necessário. `N`/`n`, cancelamento, execução não interativa ou falha de validação impedem a chamada. Depois de validar todos os vetores, grava um JSON UTF-8 nomeado `<pdf>.embeddings.<timestamp-UTC>.json` em `ingest/`, sem sobrescrever nem apagar snapshots anteriores. O arquivo contém texto, metadados, vetores, modelo, dimensão e tipo de tarefa; ele não é uma gravação no PostgreSQL. Com pip e o ambiente ativado, use `python src/ingest.py --supervised`.

   A gravação só ocorre depois que todos os embeddings foram gerados e validados; uma falha do provedor antes da conclusão não produz um snapshot parcial. A estimativa local reproduz a heurística de batching do SDK, não a contagem exata do Google. O limite de 1.000 caracteres por chunk também não garante, por si só, o limite individual de 2.048 tokens do modelo.

   Os testes automatizados exercitam a aprovação com provedor e cliente Google simulados. Verificam ordem dos textos, parâmetros, vetores normalizados, preservação dos snapshots, validação do JSON e bloqueio antes da aprovação, sem chamadas externas nem acesso ao banco. Para cenários simulados que não testam a espera, `embed_approved_chunks()` aceita `wait_for_tpm_window=False`; o CLI real não expõe esse bypass. O teste que verifica a janela usa relógio e espera simulados, sem aguardar 61 segundos reais.

4. Inicie o PostgreSQL com pgVector e confirme a extensão:

   ```powershell
   docker compose up -d
   docker exec postgres_rag psql -U postgres -d rag -c "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') AS pgvector_instalado;"
   ```

   O Compose publica o serviço somente em `127.0.0.1:5434` no host; a porta interna do PostgreSQL continua 5432. O resultado esperado para a extensão é `t`. Se retornar `f`, consulte `docker compose logs bootstrap_vector_ext` e resolva a instalação. A aplicação também verifica em modo somente leitura o banco `rag`, a extensão, o schema e a collection configurada antes da carga.

5. Para persistir um snapshot existente, informe explicitamente o caminho:

   ```console
   uv run --locked python src/ingest.py --persist-snapshot ingest/document.embeddings.20261212T212751.922329Z.json
   ```

   O comando não chama Gemini. Antes de gravar, valida o arquivo e o destino em transação somente de leitura; em terminal interativo, exibe quantos vetores da collection configurada serão removidos e exige confirmação `[S/N]`. A substituição integral segue o ADR-0007 e atinge somente `PG_VECTOR_COLLECTION_NAME`; não apaga o banco, outras collections ou volumes. Depois da carga, compara contagem, textos, metadados, dimensões e vetores persistidos com o snapshot. Falha durante a substituição pode deixar a collection configurada vazia; a operação não é atômica.

#### Fluxo automático completo

Depois de configurar o PDF, Gemini e PostgreSQL e iniciar o banco, use a seleção explícita:

```console
uv run --locked python src/ingest.py --automatic
```

Esse modo não solicita confirmação interativa: escolher `--automatic` autoriza o fluxo completo. Ele gera e valida os relatórios de extração e chunks e verifica o PostgreSQL/collection em modo somente de leitura antes de qualquer chamada ao Gemini. Por padrão, procura o snapshot timestampado mais recente que corresponda ao PDF, ao modelo, ao texto e aos metadados dos chunks atuais. Se encontrar um válido, reutiliza seus vetores sem chamar o Gemini; se não encontrar correspondência, gera embeddings e salva um novo snapshot. Para escolher um arquivo específico, use `--automatic --snapshot ingest/document.embeddings.20261212T212751.922329Z.json`; o caminho indicado precisa existir e corresponder aos dados atuais, caso contrário o comando falha sem gerar embeddings. Em ambos os casos, substitui somente a collection configurada, repete o preflight antes da escrita e compara o resultado persistido com o snapshot. Não use esse modo para apenas inspecionar ou gerar um snapshot sem persistência. A substituição não é atômica; uma falha após a exclusão pode deixar a collection vazia. O bypass foi coberto por testes simulados; nenhuma execução automática real foi feita nesta etapa.

> **Validação automatizada da inspeção e ingestão:** 89 testes de ingestão e 107 testes totais passaram. Para executá-los sem chamadas externas:
>
> ```console
> uv run --locked python -m unittest discover -s tests -p "test_ingest.py" -v
> ```
>
> Os testes simulam `load_dotenv`, `PyPDFLoader`, o provedor de embeddings e o PostgreSQL; usam arquivos temporários e não leem o `.env` local nem chamam Gemini. Em validação real, o snapshot `ingest/document.embeddings.20261212T212751.922329Z.json` foi carregado duas vezes no banco `rag`: 67 embeddings foram confirmados tanto na carga inicial quanto na reingestão. O schema foi conferido (`vector(1536)` e `jsonb`); não houve chamada Gemini durante a persistência. A verificação de escrita comparou textos, metadados, dimensões e vetores com o snapshot.
>
> **Estado da implementação:** inspeção, prévia de chunks, simulação, geração supervisionada com snapshot JSON, persistência supervisionada via `--persist-snapshot` e fluxo automático estão implementados. Busca, chat e validação ponta a ponta permanecem pendentes.

## Decisões arquiteturais

As decisões arquiteturais relevantes são registradas como ADRs no [índice de decisões](docs/adr/README.md).

Os formatos lógico e operacional estão nos [contratos de dados e operação](docs/contratos/README.md). O [ADR-0008](docs/adr/0008-adaptador-compartilhado-de-embeddings.md) registra a decisão do adaptador compartilhado. Dimensão, normalização, tarefas, compatibilidade com PGVector, schema físico, persistência e reingestão foram validados. Busca, chat e o fluxo RAG ponta a ponta permanecem pendentes.

## Entregável

Repositório público no GitHub contendo todo o código-fonte e README com instruções claras de execução do projeto.
