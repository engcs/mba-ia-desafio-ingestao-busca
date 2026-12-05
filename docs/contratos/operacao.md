# Contrato operacional do RAG

## Estado e escopo

Este documento define o fluxo esperado de ingestão e consulta do MVP. Os scripts ainda não implementam o fluxo completo; as etapas de pré-condições, carregamento por página e chunking bruto foram implementadas e cobertas por testes automatizados. As demais regras abaixo são contrato para orientar implementação e validação, não evidência de comportamento já executado.

## Ingestão

### Pré-condições iniciais (implementadas)

Antes de carregar o PDF, `src/ingest.py` verifica que `PDF_PATH`, `GOOGLE_API_KEY`, `GOOGLE_EMBEDDING_MODEL`, `DATABASE_URL` e `PG_VECTOR_COLLECTION_NAME` estão presentes e não vazias, e que `PDF_PATH` aponta para um arquivo existente. Caminhos relativos são interpretados em relação ao diretório de execução.

Essa verificação não valida a chave com o Google, não testa a conexão ou o schema do PostgreSQL, não confirma que o arquivo seja um PDF legível e não lê seu conteúdo. Não chama Gemini nem altera o banco. `GOOGLE_LLM_MODEL` não é requisito da ingestão; será necessário no chat.

Se faltar configuração, o erro informa os nomes das variáveis, nunca seus valores. A execução da etapa foi coberta por seis testes unitários:

```console
uv run --locked python -m unittest discover -s tests -p "test_ingest.py" -v
```

**Resultado:** seis testes aprovados. Eles simulam `load_dotenv` e usam arquivos temporários; não carregam o `.env` local nem um PDF real.

### Carregamento, validação e chunking bruto (implementados)

`load_pdf_pages()` usa `PyPDFLoader` no modo por página. A função falha se o loader não retornar páginas ou se nenhuma página tiver texto não branco. Páginas individuais sem texto são ignoradas; as páginas restantes mantêm o conteúdo original e a numeração zero-based fornecida pelo loader.

Para cada página com texto, `source` deve ser uma string não vazia e `page` deve ser um inteiro não negativo, sem preenchimento automático de metadados ausentes. Falhas do loader são apresentadas com o tipo da exceção, sem reproduzir mensagens que possam expor conteúdo. O fluxo não inclui OCR.

`chunk_pdf_pages()` usa `RecursiveCharacterTextSplitter` com `chunk_size=1000` e `chunk_overlap=150`, dividindo cada página separadamente. Os chunks mantêm `source` e `page` e recebem `chunk_index` global, zero-based. O overlap é um parâmetro do splitter, não uma quantidade exata garantida. Falhas são reportadas sem reproduzir conteúdo do documento.

O CLI imprime somente as quantidades de páginas, páginas com texto e chunks. Embeddings e persistência ainda não são executados. Os testes automatizados cobrem o carregamento simulado, divisão, metadados, ordem e saída do CLI: 23 testes de ingestão e 40 testes da suíte passaram.

**Validação local:** a execução direta de `load_pdf_pages()` e `chunk_pdf_pages()` sobre `document.pdf` confirmou 34 páginas com texto e 67 chunks, de 429 a 999 caracteres, com metadados e índices válidos. Essa validação não leu o `.env`, não chamou Gemini nem acessou PostgreSQL. A revisão visual das amostras do PDF também foi aprovada pelo usuário.

1. Carregar o PDF indicado por `PDF_PATH` com `PyPDFLoader`, no modo por página.
2. Preservar a origem (`source`) e a página (`page`, base zero) nos metadados. A biblioteca também fornece `page_label`; ele não substitui o número de página zero-based do contrato.
3. **Implementado:** dividir cada página em chunks de até 1.000 caracteres, com overlap configurado de 150 entre chunks contíguos da mesma página, conforme o requisito do desafio. A contagem é por caracteres, não por tokens; o overlap efetivo pode variar.
4. **Implementado:** atribuir `chunk_index` em sequência ao longo do PDF e conservar `source` e `page` em cada chunk.
5. Gerar embeddings de documento com o adaptador compartilhado de `src/embeddings.py`, que solicita 1.536 dimensões, usa `RETRIEVAL_DOCUMENT`, valida os vetores e os normaliza localmente em L2, conforme o [contrato vetorial](dados.md#contrato-vetorial).
6. Substituir o conteúdo da collection dedicada e persistir cada chunk, embedding e metadados conforme o [contrato de dados](dados.md).

`PyPDFLoader` extrai texto do PDF; o fluxo não inclui OCR de páginas digitalizadas. A documentação do modelo limita cada entrada de embedding a 2.048 tokens. O limite deve ser verificado por tokens, pois 1.000 caracteres não garantem, por si só, que qualquer texto esteja abaixo desse máximo.

### Adaptador, dimensionalidade e tipos de tarefa

O caminho aprovado é o adaptador compartilhado de `src/embeddings.py`, que implementa a interface pública `Embeddings` do LangChain por composição com `GoogleGenerativeAIEmbeddings`. O adaptador solicita explicitamente as opções nos dois métodos:

- documentos: `output_dimensionality=1536` e `RETRIEVAL_DOCUMENT`;
- perguntas: `output_dimensionality=1536` e `RETRIEVAL_QUERY`.

Na versão fixada `langchain-google-genai==2.1.9`, `output_dimensionality` é argumento dos métodos individuais e a saída é devolvida sem normalização L2 automática. `embed_query()` calcula `RETRIEVAL_QUERY` numa variável local, mas chama `_prepare_request()` com o argumento original; com o tipo não configurado na instância, o preparador usa `RETRIEVAL_DOCUMENT`. A chamada direta pelo PGVector não fornece dimensão nem tipo de tarefa, por isso o adaptador centraliza e fornece os valores explicitamente.

**Estado da execução em 2026-12-02:** adaptador implementado; 17 testes unitários aprovados; integração real com Gemini aprovada para dimensão, finitude, norma não nula, norma unitária e ranking semântico preliminar. O teste não utilizou PDF, PostgreSQL ou chat. Ele confirma duas chamadas aos métodos LangChain, não uma contagem de requisições HTTP ou unidades de cota. Os valores medidos estão no [relatório de validação](../validacoes/embeddings-gemini-2026-12-02.md).

### Lotes, cotas e falhas da API

- O adaptador delegado 2.1.9 divide embeddings de documentos em lotes de até 100 textos e estima um máximo de 20.000 tokens por lote com uma heurística; isso não equivale a contar tokens exatos.
- O transporte Google fixado repete `ServiceUnavailable` com backoff inicial de 1 segundo, máximo de 10 segundos e multiplicador 1,3, com deadline de 60 segundos para `batch_embed_contents` e `embed_content`.
- Essa política padrão não inclui erros de cota `RESOURCE_EXHAUSTED`; a aplicação não acrescenta retry específico de cota ou recuperação de lote parcial.
- Limites de RPM, TPM e RPD dependem do projeto, modelo e nível de serviço e devem ser consultados no Google AI Studio. Nenhum limite fixo ou tamanho de lote adicional foi aprovado neste contrato.
- O adaptador Google envolve exceções da API em `GoogleGenerativeAIError`; o adaptador da aplicação lança `EmbeddingProviderError` com a operação e o tipo da falha, sem reproduzir a mensagem original que poderia conter dados sensíveis.

## Ciclo de vida e reexecução

Cada execução substitui todo o conteúdo da collection dedicada. Não há ingestão incremental, deduplicação por hash, cache ou IDs determinísticos no MVP.

No caminho `PGVector.from_texts()` da versão fixada, todos os embeddings são gerados antes de inicializar o store e excluir a collection anterior. Assim, uma falha de geração de embeddings anterior à inicialização deixa a collection antiga intacta. Depois que o store é inicializado com `pre_delete_collection=True`, o PGVector exclui e confirma a collection antiga antes de criá-la novamente. Essa exclusão e a nova carga não são uma substituição atômica:

- uma falha na API de embeddings antes da exclusão preserva a collection anterior;
- uma falha depois da exclusão pode deixar a collection nova ausente ou vazia. No caminho `from_texts()` inspecionado, os vetores são gravados em uma operação transacional; escritas em múltiplas chamadas confirmadas separadamente poderiam deixar uma carga incompleta, mas não fazem parte da decisão atual;
- não há transação que cubra simultaneamente a chamada externa de embeddings, a exclusão e toda a persistência.

O alcance destrutivo fica limitado à collection configurada. A ingestão não apaga o volume Docker, o banco inteiro nem collections alheias ao projeto. O fluxo previsto é uma execução local controlada, sem coordenação de execuções concorrentes.

## Consulta e resposta

1. Gerar o embedding da pergunta com o mesmo modelo, dimensão, normalização e espaço semântico usados nos chunks, aplicando `RETRIEVAL_QUERY`.
2. Pesquisar por distância de cosseno na collection e recuperar até 10 resultados (`k=10`), conforme o requisito do desafio.
3. Iniciar sem índice vetorial aproximado: o pgVector executa busca exata quando não há índice HNSW ou IVFFlat aplicável.
4. Montar o prompt com o contexto recuperado e manter as regras existentes: responder somente com base no contexto e usar literalmente o fallback `Não tenho informações necessárias para responder sua pergunta.` quando a resposta não estiver explícita.

Não há metas aprovadas de latência, recall ou concorrência. A inclusão futura de um índice aproximado depende de medições e revisão da decisão no ADR-0006.

## Validação do adaptador e da ingestão; pendências antes de declarar o fluxo funcional

- [x] Implementar e testar a validação inicial de configuração e caminho em `src/ingest.py` (seis testes unitários; sem leitura de PDF ou chamadas externas).
- [x] Implementar e testar o carregamento por página e o chunking bruto com `PyPDFLoader` simulado (23 testes de ingestão e 40 testes totais aprovados).
- [x] Confirmar diretamente a leitura e divisão do PDF real: 34 páginas com texto e 67 chunks; sem `.env`, Gemini ou PostgreSQL.
- [x] Aprovar 17 testes unitários do adaptador, incluindo dimensão, valores finitos, vetor não nulo, normalização L2, entradas vazias, preservação da ordem e tarefas presentes nos requests construídos.
- [x] Validar com Gemini real, em uma chamada de documentos e uma de consulta, a integridade estrutural e o ranking semântico preliminar.
- [x] Verificar no código-fonte do `langchain-postgres==0.0.15` que o PGVector usa as chamadas padrão da interface; nenhuma collection foi criada ou alterada.
- [ ] Confirmar o schema físico no PostgreSQL, sem presumir que o ORM o criou corretamente.
- [ ] Validar ingestão e reingestão com uma collection de teste, incluindo comportamento diante de falhas.
- [ ] Validar recuperação de até 10 resultados, resposta baseada no contexto e fallback literal quando não houver contexto suficiente.
- [ ] Validar o fluxo ponta a ponta antes de declarar o README como instrução de uma aplicação RAG funcional.

## Modos de execução da ingestão

**Estado:** os três modos foram definidos para entrega incremental. Esta seção descreve o comportamento esperado, não opções já disponíveis na CLI.

| Ordem | Modo | Markdown | Aprovação humana | Continuidade |
| --- | --- | --- | --- | --- |
| 1 | Inspeção | Obrigatório | Não solicitada pelo comando | Informa o caminho do artefato e encerra após a validação local, sem fragmentar, chamar Gemini ou acessar o banco. |
| 2 | Supervisionado | Obrigatório | Explícita, após informar o caminho do artefato | Só continua para fragmentação, embeddings e persistência após aprovação. |
| 3 | Automático | Habilitado por padrão, mas configurável | Não solicitada | Continua após as validações obrigatórias, sem interação. Exige seleção explícita do modo. |

O modo supervisionado será o padrão do MVP quando estiver disponível. Os modos compartilham a extração e as validações, sem duplicar o pipeline. A inspeção não exige credenciais de serviços externos nem conexão com o PostgreSQL.

**Controle de qualidade comum:** validar abertura, leitura, ordem das páginas e disponibilidade de texto, sinalizando páginas vazias. Uma página vazia isolada não invalida o PDF; ausência de texto utilizável interrompe a execução. Quando habilitado, o Markdown deve corresponder à extração atual em conteúdo e ordem. Um artefato idêntico pode ser reutilizado se essa correspondência for verificada na execução corrente; a mera existência do arquivo não basta. O Markdown é um artefato de inspeção, não uma entrada da fragmentação.

**Interrupção segura:** falha em validação obrigatória ou, no modo supervisionado, recusa, cancelamento, falta de confirmação ou ambiente não interativo impedem o avanço. O comando informa o motivo sem gerar embeddings nem criar, excluir ou modificar dados no banco. A validação automática não substitui a conferência humana da qualidade da extração.

## Referências

- [PyPDFLoader](https://python.langchain.com/docs/integrations/document_loaders/pypdfloader/): extração por página e metadados.
- [Documentação de embeddings do Gemini](https://ai.google.dev/gemini-api/docs/embeddings): dimensões, limite por entrada e normalização.
- [Limites de taxa do Gemini](https://ai.google.dev/gemini-api/docs/rate-limits): quotas variáveis por projeto e modelo.
- `langchain-google-genai==2.1.9` e `langchain-postgres==0.0.15`, fixados em `uv.lock` e inspecionados localmente.
- [Relatório da validação do adaptador](../validacoes/embeddings-gemini-2026-12-02.md): testes unitários e integração com Gemini.
- [ADRs 0005–0008](../adr/README.md): persistência, vetores, reingestão e adaptador compartilhado.
