# Contrato operacional do RAG

## Estado e escopo

Este documento define o fluxo esperado de ingestão e consulta do MVP. Os scripts ainda não implementam o fluxo completo; as regras abaixo são contrato para orientar implementação e validação, não evidência de comportamento já executado.

## Ingestão

1. Carregar o PDF indicado por `PDF_PATH` com `PyPDFLoader`, no modo por página.
2. Preservar a origem (`source`) e a página (`page`, base zero) nos metadados. A biblioteca também fornece `page_label`; ele não substitui o número de página zero-based do contrato.
3. Dividir cada página em chunks de 1.000 caracteres com overlap de 150 entre chunks contíguos da mesma página, conforme o requisito do desafio. A contagem é por caracteres, não por tokens.
4. Atribuir `chunk_index` em sequência ao longo do PDF e conservar `source` e `page` em cada chunk.
5. Gerar embeddings de documento com `gemini-embedding-001`, solicitando 1.536 dimensões, usando o tipo de tarefa `RETRIEVAL_DOCUMENT` e normalizando manualmente cada vetor em L2.
6. Substituir o conteúdo da collection dedicada e persistir cada chunk, embedding e metadados conforme o [contrato de dados](dados.md).

`PyPDFLoader` extrai texto do PDF; o fluxo não inclui OCR de páginas digitalizadas. A documentação do modelo limita cada entrada de embedding a 2.048 tokens. O limite deve ser verificado por tokens, pois 1.000 caracteres não garantem, por si só, que qualquer texto esteja abaixo desse máximo.

### Dimensionalidade e tipos de tarefa

Antes da implementação funcional, deverá ser definido e testado um caminho que assegure as opções para ambos os tipos de chamada:

- documentos: `output_dimensionality=1536` e `RETRIEVAL_DOCUMENT`;
- perguntas: `output_dimensionality=1536` e `RETRIEVAL_QUERY`.

Na versão fixada `langchain-google-genai==2.1.9`, `output_dimensionality` é argumento dos métodos individuais. O `PGVector` chama `embed_documents()` e `embed_query()` sem fornecer esse argumento; portanto, a combinação direta das interfaces não garante 1.536 dimensões. A mesma versão calcula `RETRIEVAL_QUERY` em `embed_query()`, mas não passa o valor calculado ao preparador da requisição, que pode usar `RETRIEVAL_DOCUMENT` como padrão. A forma concreta de adaptação ainda não foi aprovada nem implementada. Não se deve persistir vetores até que ambos os caminhos tenham sido verificados.

### Lotes, cotas e falhas da API

- O adaptador 2.1.9 divide embeddings em lotes de até 100 textos e estima um máximo de 20.000 tokens por lote com uma heurística; isso não equivale a contar tokens exatos.
- A configuração de retry do método `batch_embed_contents` repete `ServiceUnavailable` com backoff inicial de 1 segundo, máximo de 10 segundos e multiplicador 1,3, com deadline e timeout de 60 segundos.
- Essa política padrão não inclui erros de cota `RESOURCE_EXHAUSTED`; não há retry específico de cota ou recuperação de lote parcial implementados.
- Limites de RPM, TPM e RPD dependem do projeto, modelo e nível de serviço e devem ser consultados no Google AI Studio. Nenhum limite fixo ou tamanho de lote adicional foi aprovado neste contrato.
- O adaptador envolve exceções da API em `GoogleGenerativeAIError`. A falha deve ser reportada e interromper a ingestão; não se deve marcar a carga como concluída.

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

## Validação necessária antes de declarar o fluxo funcional

- Verificar, em ambiente de teste, a dimensão e a norma L2 dos embeddings de documento e de consulta.
- Verificar o tipo de tarefa efetivamente enviado em cada chamada.
- Confirmar o schema físico no PostgreSQL, sem presumir que o ORM o criou corretamente.
- Validar ingestão e reingestão com uma collection de teste, incluindo comportamento diante de falhas.
- Validar recuperação de até 10 resultados, resposta baseada no contexto e fallback literal quando não houver contexto suficiente.
- Validar o fluxo ponta a ponta antes de atualizar o README para indicar que está funcional.

## Referências

- [PyPDFLoader](https://python.langchain.com/docs/integrations/document_loaders/pypdfloader/): extração por página e metadados.
- [Documentação de embeddings do Gemini](https://ai.google.dev/gemini-api/docs/embeddings): dimensões, limite por entrada e normalização.
- [Limites de taxa do Gemini](https://ai.google.dev/gemini-api/docs/rate-limits): quotas variáveis por projeto e modelo.
- `langchain-google-genai==2.1.9` e `langchain-postgres==0.0.15`, fixados em `uv.lock` e inspecionados localmente.
- [ADRs 0005–0007](../adr/README.md): persistência, vetores e reingestão.
