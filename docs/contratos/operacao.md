# Contrato operacional do RAG

## Estado e escopo

Este documento define o fluxo esperado de ingestão e consulta do MVP. O fluxo RAG completo ainda não está implementado. As pré-condições, o carregamento por página, a exportação Markdown, o chunking bruto, a prévia local, os modos supervisionados e automático, a geração/leitura/validação de snapshots JSON e sua persistência no PostgreSQL estão implementados. Busca, consulta e chat continuam pendentes.

## Ingestão

### Pré-condições iniciais (implementadas)

`validate_ingest_preconditions()` verifica as cinco variáveis exigidas para a continuação futura da ingestão (`PDF_PATH`, `GOOGLE_API_KEY`, `GOOGLE_EMBEDDING_MODEL`, `DATABASE_URL` e `PG_VECTOR_COLLECTION_NAME`). O modo de inspeção usado pela CLI chama `validate_inspection_preconditions()`: exige somente `PDF_PATH` e confirma que aponta para um arquivo existente. Caminhos relativos são interpretados em relação ao diretório de execução.

As pré-condições verificam presença e caminho; não validam a chave com o Google nem testam a conexão ou o schema do PostgreSQL. O modo de inspeção então abre o PDF localmente, mas não chama Gemini nem altera o banco. `GOOGLE_LLM_MODEL` não é requisito da inspeção nem da ingestão; será necessário no chat.

`validate_supervised_preconditions()` exige `PDF_PATH`, `GOOGLE_API_KEY` e `GOOGLE_EMBEDDING_MODEL`, valida `GOOGLE_EMBEDDING_TPM_LIMIT` quando definida e confirma que o caminho aponta para um arquivo existente. A variável de limite é opcional e assume 25.000 tokens estimados por minuto. O modo não exige `DATABASE_URL` nem `PG_VECTOR_COLLECTION_NAME`, não testa a chave com o Google e não conecta ao PostgreSQL.

Se faltar configuração, o erro informa os nomes das variáveis, nunca seus valores. Os testes unitários cobrem as pré-condições de ingestão, inspeção e modo supervisionado, inclusive o valor padrão e a validação do orçamento TPM:

```console
uv run --locked python -m unittest discover -s tests -p "test_ingest.py" -v
```

**Resultado:** dez testes aprovados. Eles simulam `load_dotenv` e usam arquivos temporários; não carregam o `.env` local nem um PDF real.

### Carregamento, Markdown e chunking bruto (implementados)

`load_pdf_pages()` usa `PyPDFLoader` no modo por página. A função falha se o loader não retornar páginas ou se nenhuma página tiver texto não branco. Páginas individuais sem texto são registradas e excluídas da lista de páginas com texto; as restantes mantêm o conteúdo original e a numeração zero-based fornecida pelo loader.

Para cada página carregada, `page` deve ser um inteiro que corresponda à posição da página no resultado do loader, garantindo ordem contínua em base zero; não há preenchimento automático de metadados ausentes. Para cada página com texto, `source` deve ser uma string não vazia. Falhas do loader são apresentadas com o tipo da exceção, sem reproduzir mensagens que possam expor conteúdo. O fluxo não inclui OCR.

`export_pages_markdown()` grava o texto extraído em UTF-8 em `ingest/`, dentro do projeto, com o mesmo nome-base do PDF e extensão `.md`. Cada página com texto recebe um título de página (base um) e um bloco de texto literal; não são inferidas tabelas nem seções. PDFs de mesmo nome-base compartilham o destino: a execução reutiliza um arquivo idêntico e falha sem sobrescrever se o destino já tiver conteúdo diferente. O arquivo contém o texto do documento e pode ser versionado conforme a decisão do projeto.

`chunk_pdf_pages()` usa `RecursiveCharacterTextSplitter` com `chunk_size=1000` e `chunk_overlap=150`, dividindo cada página separadamente. Os chunks mantêm `source` e `page` e recebem `chunk_index` global, zero-based. O overlap é um parâmetro do splitter, não uma quantidade exata garantida. Falhas são reportadas sem reproduzir conteúdo do documento.

### Prévia e validação local dos chunks (implementadas)

`python src/ingest.py --preview-chunks` reutiliza a inspeção e divide cada página localmente. Exige somente `PDF_PATH`; não chama Gemini nem acessa o PostgreSQL. Além do Markdown da extração, grava `ingest/<nome>.chunks.md` com o conteúdo integral de cada chunk, seu índice global, a página de origem, o intervalo de caracteres `[início, fim)` em base zero e o overlap efetivo com o chunk anterior da página.

Os offsets são obtidos pelo splitter para esta validação e removidos dos metadados dos objetos `Document`; somente `source`, `page` e `chunk_index` permanecem como metadados lógicos do chunk. Os títulos, métricas e cercas Markdown são elementos do relatório e não integram o texto dos chunks nem os embeddings.

A validação falha antes de qualquer integração externa se houver chunks vazios, acima de 1.000 caracteres, fora de ordem, com índice ou origem inválidos, cujo conteúdo não corresponda ao intervalo indicado, ou se houver caracteres não brancos da página sem cobertura. Espaços em branco omitidos nas bordas são contados no relatório, pois o splitter pode removê-los. O overlap efetivo é calculado pelos intervalos de origem; pode diferir do valor configurado de 150.

O arquivo idêntico é reutilizado; um destino existente com conteúdo divergente causa falha sem sobrescrita. O relatório contém o texto do PDF e repete regiões de overlap; sua revisão é humana e seu versionamento requer avaliar o conteúdo. Essa etapa confirma propriedades estruturais e cobertura, não a qualidade semântica dos limites nem a qualidade de recuperação.

O modo de inspeção padrão imprime as quantidades de páginas e páginas com texto, a lista de páginas vazias em base um e o caminho do Markdown validado, sem imprimir conteúdo. Exige somente `PDF_PATH` e encerra antes do chunking. Em 2026-12-12, passaram 89 testes de ingestão e 107 testes da suíte, cobrindo carregamento simulado, exportação, divisão, offsets, cobertura, metadados, ordem, saída do CLI, simulação, aprovação, limite TPM, snapshots, seleção/reuso de snapshot, preflight read-only, confirmação da substituição e validação posterior. Persistência está implementada; busca, chat e validação ponta a ponta permanecem pendentes.

**Validação local:** a inspeção do PDF real confirmou 34 páginas com texto, nenhuma página vazia. A prévia local validou 67 chunks, de 429 a 999 caracteres, com offsets correspondentes às páginas e cobertura de todo o conteúdo não branco. Os relatórios foram gravados em diretório temporário nesta validação. Não houve chamada a Gemini nem acesso ao PostgreSQL. A revisão humana dos limites foi aprovada pelo responsável.

**Simulação supervisionada:** `--simulate-supervised` apresenta os relatórios e solicita confirmação `[S/N]` em terminal interativo; `S` ou `s` confirma e `N` ou `n` recusa. Outra resposta é informada como inválida e a pergunta é repetida, sem chamar o provedor. Após a confirmação, encaminha os textos dos mesmos chunks validados a uma função fictícia local, que devolve vetores sem significado semântico em memória. Recusa, cancelamento ou ausência de terminal impedem a chamada. A simulação não utiliza o adaptador Gemini nem acessa o banco e não constitui o modo supervisionado completo.

**Ingestão supervisionada e snapshot local:** `--supervised` exige as configurações de PDF e Gemini, mas não variáveis nem conexão com o banco. Depois de gerar e validar a prévia, o CLI calcula e mostra a estimativa local de tokens, o número de grupos e o orçamento por minuto; então pede aprovação explícita em terminal interativo. A aprovação encaminha os mesmos textos da prévia, na ordem original, ao adaptador compartilhado, aguardando quando o orçamento da janela móvel exigir. Os embeddings são validados e normalizados. Quando todos estão prontos, a aplicação grava um JSON UTF-8 em `ingest/<pdf>.embeddings.<timestamp-UTC>.json`, usando arquivo temporário e renomeação atômica; snapshots anteriores não são sobrescritos nem removidos. O JSON inclui texto de cada chunk, metadados, vetor, modelo, dimensão e tipo de tarefa. Recusa, cancelamento, entrada inválida não corrigida ou ausência de terminal impedem a criação do adaptador. Falhas de geração ou validação não criam snapshot. O JSON pode ser versionado e estudado; ainda não é consumido por uma integração PostgreSQL.

**Leitura local do snapshot:** `load_embeddings_json(path)` lê somente o arquivo explicitamente indicado, sem procurar automaticamente o mais recente e sem acessar Gemini ou PostgreSQL. Valida schema versão 1, configuração vetorial do modelo, contagem, texto, metadados mínimos (`source`, `page`, `chunk_index`), ordem contínua dos chunks, dimensão, finitude e norma L2 unitária dos vetores. Retorna documentos e vetores em memória na ordem do snapshot; não grava nem altera arquivos. Falhas de leitura ou validação interrompem o fluxo antes de qualquer persistência.

**Persistência supervisionada do snapshot:** `--persist-snapshot <JSON>` valida o snapshot e exige `DATABASE_URL`, `PG_VECTOR_COLLECTION_NAME`, `GOOGLE_API_KEY` e `GOOGLE_EMBEDDING_MODEL`; o modelo configurado deve corresponder ao snapshot. A pré-verificação abre uma transação somente de leitura, exige o banco `rag`, confirma a extensão `vector`, verifica que as duas tabelas PGVector estão ausentes ou presentes juntas e, quando presentes, exige `vector(1536)` e `jsonb`. Ela consulta apenas a collection configurada. Em terminal interativo, o comando informa a quantidade atual e solicita aprovação antes de qualquer escrita. Após a aprovação, usa `PGVector.from_embeddings()` com os vetores existentes no JSON, sem recalcular embeddings, com distância por cosseno e criação da extensão desabilitada. A substituição segue o ADR-0007 e pode deixar a collection vazia se a carga falhar depois da exclusão. Após a gravação, uma leitura somente de leitura compara quantidade, textos, metadados, dimensionalidade e valores dos vetores com o snapshot. Nenhum volume ou collection alheia é alterado.

**Modo automático:** `--automatic` é a seleção explícita para executar sem prompts interativos. Exige as mesmas configurações de ingestão e valida os relatórios de extração/chunks. Antes de qualquer chamada Gemini, executa preflight read-only e interrompe o fluxo se o destino não for válido. Por padrão, procura em `ingest/` os snapshots timestampados do mesmo nome-base de PDF, do mais recente para o mais antigo, carregando e validando cada candidato até encontrar um com o mesmo arquivo de origem, modelo, textos e metadados atuais dos chunks. Snapshot corrompido é ignorado na busca automática; snapshot válido mas incompatível não é reutilizado. Se nenhum corresponder, gera embeddings e grava um novo snapshot UTC. Com `--automatic --snapshot <JSON>`, considera somente o caminho explicitamente indicado: arquivo ausente, inválido ou incompatível interrompe o fluxo sem gerar embeddings. Em ambos os caminhos, `persist_snapshot_to_postgres()` recebe o artefato carregado do JSON, repete a pré-verificação read-only antes da escrita e compara conteúdo e vetores persistidos. A escolha explícita do modo autoriza a substituição sem prompt; somente a collection configurada é afetada, e a operação permanece não atômica. Os testes simulam provedor e banco e verificam seleção, compatibilidade, ausência de chamadas Gemini ao reutilizar e bloqueio quando o preflight falha.

**Validação real em 2026-12-12:** o schema foi criado no PostgreSQL do projeto e conferido como `vector(1536)`/`jsonb`, com pgvector 0.8.7. O snapshot `document.embeddings.20261212T212751.922329Z.json` foi carregado duas vezes: a primeira carga criou a collection configurada com 67 embeddings; a segunda substituiu essa mesma collection e confirmou novamente os 67 registros. A validação posterior comparou os valores armazenados com o snapshot, aceitando somente a diferença de precisão Float32 (`1e-6`). Não houve chamada ao Gemini. A URL local conectou ao banco e ao cluster previamente autorizados.

Em testes automatizados, `embed_approved_chunks()` recebe uma fábrica simulada; o adaptador real só é instanciado depois da aprovação. Os testes verificam ordem, cardinalidade, dimensão, normalização, divisão pelo orçamento, espera entre janelas, conteúdo e integridade do JSON e preservação de snapshots sem chamadas à API nem acesso ao PostgreSQL. Nos cenários simulados que não verificam a espera, `wait_for_tpm_window=False` mantém a divisão em grupos, mas pula a pausa; a CLI não expõe esse bypass e mantém a espera habilitada. O teste do intervalo usa relógio e sleeper simulados, sem aguardar tempo real. A estimativa reproduz a heurística do SDK para controlar o ritmo; não é a contagem exata do Google e não garante que cada texto fique abaixo do limite individual em tokens do Gemini.

1. Carregar o PDF indicado por `PDF_PATH` com `PyPDFLoader`, no modo por página.
2. Preservar a origem (`source`) e a página (`page`, base zero) nos metadados. A biblioteca também fornece `page_label`; ele não substitui o número de página zero-based do contrato.
3. **Implementado:** dividir cada página em chunks de até 1.000 caracteres, com overlap configurado de 150 entre chunks contíguos da mesma página, conforme o requisito do desafio. A contagem é por caracteres, não por tokens; o overlap efetivo pode variar.
4. **Implementado:** atribuir `chunk_index` em sequência ao longo do PDF e conservar `source` e `page` em cada chunk.
5. **Implementado até o snapshot local:** gerar embeddings de documento com o adaptador compartilhado de `src/embeddings.py`, que solicita 1.536 dimensões, usa `RETRIEVAL_DOCUMENT`, valida os vetores e os normaliza localmente em L2, conforme o [contrato vetorial](dados.md#contrato-vetorial). Após aprovação e validação de todos os resultados, salvar os chunks, metadados e vetores em JSON timestampado, sem substituir snapshots anteriores.
6. **Implementado:** carregar um snapshot JSON explícito, confirmar interativamente a collection configurada, substituir seu conteúdo e verificar a persistência de chunks, embeddings e metadados conforme o [contrato de dados](dados.md).

`PyPDFLoader` extrai texto do PDF; o fluxo não inclui OCR de páginas digitalizadas. A documentação do modelo limita cada entrada de embedding a 2.048 tokens. O modo supervisionado exige aprovação antes do envio e calcula uma estimativa local compatível com a heurística de batching do SDK. Essa estimativa controla o ritmo agregado, mas não é a contagem exata do Google nem garante que cada texto esteja abaixo do limite individual. Se o Gemini rejeitar uma entrada, a execução falha antes de qualquer persistência.

### Adaptador, dimensionalidade e tipos de tarefa

O caminho aprovado é o adaptador compartilhado de `src/embeddings.py`, que implementa a interface pública `Embeddings` do LangChain por composição com `GoogleGenerativeAIEmbeddings`. O adaptador solicita explicitamente as opções nos dois métodos:

- documentos: `output_dimensionality=1536` e `RETRIEVAL_DOCUMENT`;
- perguntas: `output_dimensionality=1536` e `RETRIEVAL_QUERY`.

Na versão fixada `langchain-google-genai==2.1.9`, `output_dimensionality` é argumento dos métodos individuais e a saída é devolvida sem normalização L2 automática. `embed_query()` calcula `RETRIEVAL_QUERY` numa variável local, mas chama `_prepare_request()` com o argumento original; com o tipo não configurado na instância, o preparador usa `RETRIEVAL_DOCUMENT`. A chamada direta pelo PGVector não fornece dimensão nem tipo de tarefa, por isso o adaptador centraliza e fornece os valores explicitamente.

**Estado da execução em 2026-12-02:** adaptador implementado; 17 testes unitários aprovados; integração real com Gemini aprovada para dimensão, finitude, norma não nula, norma unitária e ranking semântico preliminar. O teste não utilizou PDF, PostgreSQL ou chat. Ele confirma duas chamadas aos métodos LangChain, não uma contagem de requisições HTTP ou unidades de cota. Os valores medidos estão no [relatório de validação](../validacoes/embeddings-gemini-2026-12-02.md).

### Lotes, cotas e falhas da API

- O adaptador delegado `langchain-google-genai==2.1.9` divide embeddings de documentos em lotes de até 100 textos e estima um máximo de 20.000 tokens por chamada com uma heurística; isso não equivale a contar tokens exatos.
- A orquestração supervisionada agrupa os chunks até `GOOGLE_EMBEDDING_TPM_LIMIT` tokens estimados e aplica esse orçamento numa janela móvel de 60 segundos, com um segundo adicional de segurança. O padrão é 25.000, abaixo do limite gratuito observado de 30.000 TPM, e a aplicação aguarda a liberação da janela antes de enviar outro grupo. O teto local pode ser reduzido ou ajustado conforme a cota do projeto.
- Cada grupo é enviado sequencialmente; o SDK ainda pode dividi-lo em chamadas internas de até 20.000 tokens estimados. O orçamento do grupo é reservado conservadoramente após a conclusão da chamada, inclusive em caso de falha.
- O transporte Google fixado repete `ServiceUnavailable` com backoff inicial de 1 segundo, máximo de 10 segundos e multiplicador 1,3, com deadline de 60 segundos para `batch_embed_contents` e `embed_content`.
- Essa política padrão não inclui erros de cota `RESOURCE_EXHAUSTED`; a aplicação não acrescenta retry específico de cota ou recuperação de lote parcial.
- Limites de RPM, TPM e RPD dependem do projeto, modelo e nível de serviço e devem ser consultados no Google AI Studio. O orçamento local controla somente os envios feitos por esta execução; não contabiliza chamadas concorrentes externas ao processo.
- O adaptador Google envolve exceções da API em `GoogleGenerativeAIError`; o adaptador da aplicação lança `EmbeddingProviderError` com a operação e o tipo da falha, sem reproduzir a mensagem original que poderia conter dados sensíveis.

## Ciclo de vida e reexecução

Cada execução substitui todo o conteúdo da collection dedicada. Não há ingestão incremental, deduplicação por hash, cache ou IDs determinísticos no MVP.

No caminho implementado, o snapshot é validado e todos os embeddings já existem antes de inicializar o store. `PGVector.from_embeddings()` recebe os vetores prontos, portanto não chama o provedor. Depois que o store é inicializado com `pre_delete_collection=True`, o PGVector exclui e confirma a collection antiga antes de criá-la novamente. Essa exclusão e a nova carga não são uma substituição atômica:

- uma falha ao ler/validar o snapshot ou na pré-verificação read-only ocorre antes da exclusão e preserva a collection anterior;
- uma falha depois da exclusão pode deixar a collection nova ausente ou vazia. No caminho `from_embeddings()` usado, os vetores são gravados em uma operação transacional; escritas em múltiplas chamadas confirmadas separadamente poderiam deixar uma carga incompleta, mas não fazem parte da decisão atual;
- não há transação que cubra a exclusão e toda a persistência.

O alcance destrutivo fica limitado à collection configurada. A ingestão não apaga o volume Docker, o banco inteiro nem collections alheias ao projeto. O fluxo previsto é uma execução local controlada, sem coordenação de execuções concorrentes.

## Consulta e resposta

1. Gerar o embedding da pergunta com o mesmo modelo, dimensão, normalização e espaço semântico usados nos chunks, aplicando `RETRIEVAL_QUERY`.
2. Pesquisar por distância de cosseno na collection e recuperar até 10 resultados (`k=10`), conforme o requisito do desafio.
3. Iniciar sem índice vetorial aproximado: o pgVector executa busca exata quando não há índice HNSW ou IVFFlat aplicável.
4. Montar o prompt com o contexto recuperado e manter as regras existentes: responder somente com base no contexto e usar literalmente o fallback `Não tenho informações necessárias para responder sua pergunta.` quando a resposta não estiver explícita.

Não há metas aprovadas de latência, recall ou concorrência. A inclusão futura de um índice aproximado depende de medições e revisão da decisão no ADR-0006.

## Validação do adaptador e da ingestão; pendências antes de declarar o fluxo funcional

- [x] Implementar e testar a validação inicial de configuração e caminho em `src/ingest.py` (seis testes unitários na etapa inicial; sem leitura de PDF ou chamadas externas).
- [x] Implementar e testar o carregamento por página e o chunking bruto com `PyPDFLoader` simulado (23 testes de ingestão e 40 testes totais aprovados).
- [x] Confirmar diretamente a leitura e divisão do PDF real: 34 páginas com texto e 67 chunks; sem `.env`, Gemini ou PostgreSQL.
- [x] Aprovar 17 testes unitários do adaptador, incluindo dimensão, valores finitos, vetor não nulo, normalização L2, entradas vazias, preservação da ordem e tarefas presentes nos requests construídos.
- [x] Validar com Gemini real, em uma chamada de documentos e uma de consulta, a integridade estrutural e o ranking semântico preliminar.
- [x] Verificar no código-fonte do `langchain-postgres==0.0.15` que o PGVector usa as chamadas padrão da interface; nenhuma collection foi criada ou alterada.
- [x] Confirmar o schema físico no PostgreSQL, sem presumir que o ORM o criou corretamente: tabelas LangChain, `vector(1536)`, `jsonb` e extensão pgvector 0.8.7.
- [x] Validar persistência e reingestão do snapshot real na collection configurada: 67 embeddings confirmados após cada execução, sem chamada ao Gemini.
- [x] Cobrir por testes simulados pré-verificação read-only, recusa sem terminal, confirmação explícita e falha de confirmação por cardinalidade divergente.
- [ ] Exercitar falha real após a exclusão da collection; permanece pendente porque essa operação pode deixar a collection sem dados e não é atômica.
- [ ] Validar recuperação de até 10 resultados, resposta baseada no contexto e fallback literal quando não houver contexto suficiente.
- [ ] Validar o fluxo ponta a ponta antes de declarar o README como instrução de uma aplicação RAG funcional.

## Modos de execução da ingestão

**Estado:** inspeção, geração supervisionada de snapshot, persistência supervisionada desse snapshot e fluxo automático implementados. A opção `--preview-chunks` executa validação local adicional, mas não oferece seleção nem continuidade dos três modos.

| Ordem | Modo | Markdown por página | Relatório de chunks | Aprovação humana | Continuidade |
| --- | --- | --- | --- | --- | --- |
| 1 | Inspeção | Obrigatório | Não gerado pelo modo; disponível separadamente via `--preview-chunks` | Não solicitada | **Implementado:** valida PDF e Markdown desta execução, informa contagens e caminho e encerra antes de fragmentar. |
| 2 | Supervisionado | Obrigatório | Obrigatório para revisão | Explícita antes da geração; nova confirmação antes de substituir a collection | **Implementado em duas invocações explícitas:** `--supervised` preserva o snapshot JSON; `--persist-snapshot <JSON>` substitui e verifica somente a collection configurada. |
| 3 | Automático | Obrigatório | Obrigatório; ambos validados sem revisão humana | Não solicitada; a seleção explícita `--automatic` autoriza o fluxo completo | **Implementado:** reutiliza snapshot compatível (explícito ou mais recente) sem Gemini; se não houver, gera snapshot novo; persiste e verifica somente a collection configurada. |

O modo supervisionado é o caminho interativo do MVP. Os modos compartilham a extração e as validações, sem duplicar o pipeline. Inspeção e prévia local exigem somente `PDF_PATH`; a geração supervisionada exige credenciais Gemini, mas não configuração nem conexão com o PostgreSQL. A persistência supervisionada de um snapshot é uma execução separada, não chama Gemini e exige configuração e conexão com o PostgreSQL. O modo automático exige as configurações de Gemini e PostgreSQL e encadeia os dois efeitos externos somente depois de validar relatórios/chunks e o destino em modo somente de leitura.

**Controle de qualidade implementado na inspeção:** validar abertura e leitura, exigir que `page` corresponda à posição base zero no resultado do loader e verificar que páginas com texto têm `source`. Páginas vazias são registradas e informadas sem renumeração; uma página vazia isolada não invalida o PDF. Ausência de texto utilizável interrompe a execução. O Markdown é gerado a partir das páginas desta execução, e seus bytes são lidos e comparados com a representação esperada. Arquivo idêntico é reutilizado; arquivo divergente causa falha sem sobrescrita. Essa comparação confirma fidelidade à extração, não a qualidade semântica da extração em relação ao PDF. O Markdown é artefato de inspeção, não entrada da fragmentação.

**Interrupção segura:** falha em validação obrigatória ou, no modo supervisionado, recusa, cancelamento, falta de confirmação ou ambiente não interativo impedem a criação do provedor. Uma falha do Gemini interrompe a execução sem avançar para persistência. Esta etapa não cria, exclui nem modifica dados no banco. A validação automática não substitui a conferência humana da qualidade da extração.

No modo supervisionado, a aprovação ocorre depois da geração e validação dos artefatos e da revisão humana do relatório de chunks, mas antes do envio dos textos ao Gemini. A confirmação abrange todos os chunks validados. Uma recusa ou ausência de confirmação interrompe o processo. A revisão não conta tokens e não garante o limite de entrada do modelo. A geração em memória não acessa o banco; a persistência exige etapa e autorização próprias. No modo automático, omitir a gravação do relatório não dispensará as validações estruturais e de cobertura.

## Referências

- [PyPDFLoader](https://python.langchain.com/docs/integrations/document_loaders/pypdfloader/): extração por página e metadados.
- [Documentação de embeddings do Gemini](https://ai.google.dev/gemini-api/docs/embeddings): dimensões, limite por entrada e normalização.
- [Limites de taxa do Gemini](https://ai.google.dev/gemini-api/docs/rate-limits): quotas variáveis por projeto e modelo.
- `langchain-google-genai==2.1.9` e `langchain-postgres==0.0.15`, fixados em `uv.lock` e inspecionados localmente.
- [Relatório da validação do adaptador](../validacoes/embeddings-gemini-2026-12-02.md): testes unitários e integração com Gemini.
- [ADRs 0005–0008](../adr/README.md): persistência, vetores, reingestão e adaptador compartilhado.
