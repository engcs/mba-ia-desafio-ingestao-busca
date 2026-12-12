# ADR-0008: Centralizar o contrato de embeddings em adaptador próprio

- **Status:** Aceito
- **Data:** 2026-12-05

## Contexto

O projeto fixou `langchain-google-genai==2.1.9`, `gemini-embedding-001` e 1.536 dimensões, conforme os ADRs 0004 e 0006. A ingestão e a consulta precisam aplicar os mesmos parâmetros vetoriais, embora o LangChain PGVector invoque apenas `embed_documents(texts)` e `embed_query(text)` pela interface padrão.

Decisão aprovada pelo responsável pelo projeto em 2026-12-02.

A inspeção do código-fonte instalado da versão 2.1.9 confirmou que:

- `GoogleGenerativeAIEmbeddings.embed_documents()` e `embed_query()` aceitam `output_dimensionality`, mas não o definem como padrão para a aplicação.
- Os métodos retornam os valores recebidos do provedor sem normalização L2.
- `embed_query()` calcula `task_type_to_use`, mas passa o argumento original `task_type` a `_prepare_request()`. Com `task_type=None` e `self.task_type=None`, `_prepare_request()` escolhe `RETRIEVAL_DOCUMENT`, não `RETRIEVAL_QUERY`.
- `embed_documents()` encaminha o `task_type` e a dimensionalidade fornecidos, e delega o batching a `_prepare_batches()` e `batch_embed_contents()`.

O PGVector de `langchain-postgres==0.0.15` chama `embedding_function.embed_documents(texts)` ao adicionar textos e `embeddings.embed_query(query)` nas buscas, sem passar argumentos específicos do Gemini. Portanto, a garantia precisa residir no objeto compartilhado, não em parâmetros que os consumidores não enviam.

## Requisitos e critérios de decisão

- Cumprir o contrato de 1.536 dimensões, normalização L2 e tarefas distintas para documentos e consultas do ADR-0006.
- Implementar a interface pública `Embeddings` do LangChain para manter compatibilidade com PGVector e consumidores LangChain.
- Centralizar a configuração para evitar divergência entre ingestão e consulta.
- Permanecer independente da estratégia de persistência.
- Delegar batching e retry ao adaptador e cliente Google fixados, sem acrescentar política própria no MVP.
- Não introduzir dependências ou abstrações genéricas sem necessidade demonstrada.

## Alternativas consideradas

1. Repetir a configuração explícita de dimensionalidade e tarefa em `ingest.py` e `search.py`.
2. Criar um adaptador compartilhado que implemente `Embeddings` por composição e encapsule `GoogleGenerativeAIEmbeddings`.
3. Atualizar as dependências LangChain para procurar uma correção upstream.
4. Integrar diretamente com o SDK do Google, sem `GoogleGenerativeAIEmbeddings`.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| Configuração repetida nos consumidores | Mudança inicial pequena; usa diretamente o adaptador instalado | Duplica regras, permite divergência e não resolve chamadas internas de PGVector que não recebem os parâmetros extras | Não adotada |
| Adaptador próprio compartilhado | Centraliza parâmetros e validações; conserva a interface LangChain e permite testes unitários sem API | Mantém código próprio a revisar quando o contrato do provedor ou as dependências mudarem | Adotada |
| Atualizar dependências | Pode incorporar correções upstream e reduzir manutenção própria | Não há necessidade comprovada de atualização; exige revalidar compatibilidade e lockfile, e não garante por si só o contrato de normalização | Não adotada neste momento |
| SDK Google direto | Dá controle direto sobre os requests específicos do provedor | Abandona a integração LangChain já fixada, aumenta o acoplamento ao SDK e exige adaptar respostas e erros | Não adotada |

## Decisão

Implementar `src/embeddings.py` com um adaptador próprio por composição. O componente implementará `langchain_core.embeddings.Embeddings` e encapsulará `GoogleGenerativeAIEmbeddings`.

O adaptador aplicará em todas as chamadas:

- `output_dimensionality=1536`;
- `RETRIEVAL_DOCUMENT` em `embed_documents()`;
- `RETRIEVAL_QUERY` em `embed_query()`;
- validação de quantidade e dimensionalidade, valores finitos e norma não nula;
- normalização L2 local e validação da norma unitária com tolerância absoluta de `1e-12`.

O adaptador delegará batching e retry ao adaptador/cliente Google das versões fixadas. Não implementará retry próprio.

O componente não dependerá do PGVector nem de Psycopg. A persistência A continua sendo LangChain PGVector no MVP, conforme ADR-0005. Psycopg e SQL próprio permanecem uma possível persistência B futura; nenhuma migração é aprovada por este ADR.

## O que não fazer

- Não repetir configuração vetorial em `ingest.py` ou `search.py`; ambos deverão consumir o adaptador compartilhado quando implementados.
- Não acoplar o adaptador a PDF, fragmentação, persistência, collections, SQL ou modelo de chat.
- Não introduzir cliente de outro provedor, factory, registry ou hierarquia genérica.
- Não adicionar retry próprio nem alterar batching sem evidência e revisão da decisão.
- Não tratar normalização como requisito do pgVector: ela é uma decisão do contrato da aplicação.

## Justificativa

O adaptador compartilhado resolve numa única fronteira as diferenças entre as assinaturas do provedor e as chamadas indiretas feitas pelo LangChain. A composição preserva o cliente Gemini fixado, enquanto a implementação da interface padrão permite que PGVector continue chamando `embed_documents()` e `embed_query()` sem conhecer parâmetros exclusivos do provedor.

Normalizar é uma operação local determinística, não consome outra chamada à API e não altera matematicamente a similaridade cosseno entre vetores não nulos, pois a divisão por norma multiplica cada vetor por um escalar positivo. A normalização integra o contrato da aplicação; não é uma exigência do pgVector.

## Consequências

### Positivas

- Um único componente aplica a mesma dimensão e as tarefas corretas em todas as chamadas.
- Vetores inválidos são rejeitados antes de serem entregues à persistência ou busca.
- A interface `Embeddings` mantém compatibilidade com PGVector sem criar ou alterar collections.
- Testes unitários podem validar o contrato sem consumir a API.

### Negativas

- O projeto passa a manter um adaptador próprio cujo comportamento deve ser reavaliado quando as versões LangChain/Google mudarem.
- A normalização e as validações acrescentam processamento local e podem interromper o fluxo quando a saída do provedor violar o contrato.
- A API continua sujeita a indisponibilidade, limites de cota e política de retry do cliente fixado.

## Limitações e riscos conhecidos

- A integração real validou a estrutura dos vetores e produziu um ranking semântico preliminar; isso não comprova persistência, recuperação ponta a ponta ou qualidade geral do modelo.
- Os testes do adaptador não comprovam o schema físico do PostgreSQL nem o comportamento de uma collection existente.
- A tolerância `1e-12` verifica os vetores normalizados em precisão Python antes de persistência; o armazenamento Float32 pode introduzir diferença numérica adicional.
- Mudanças na precedência de `task_type`, nas assinaturas públicas ou nas políticas de batch/retry das dependências exigem reavaliação.

## Condições que justificariam uma revisão futura

- Uma versão suportada de `langchain-google-genai` corrigir e documentar o encaminhamento de dimensão e tarefa sem perder compatibilidade com PGVector.
- Uma mudança de modelo, provedor, interface de embeddings ou versão de persistência exigir outro contrato.
- Testes ou medições demonstrarem que a tolerância, normalização ou política nativa de batch/retry precisam mudar.
- A persistência B com Psycopg/SQL for aprovada; o adaptador deve continuar independente da persistência.

## Referências e evidências

- Código instalado de `langchain-google-genai==2.1.9`: `GoogleGenerativeAIEmbeddings.embed_documents()`, `embed_query()`, `_prepare_request()` e `_prepare_batches()` em `langchain_google_genai/embeddings.py`.
- Código instalado de `langchain-postgres==0.0.15`: `PGVector.add_texts()` e `PGVector.similarity_search_with_score()` usam as chamadas padrão da interface `Embeddings`.
- Código instalado de `google-ai-generativelanguage==0.6.18`: o transporte fixa retry nativo para `ServiceUnavailable`; `RESOURCE_EXHAUSTED` não integra esse predicado.
- Versões diretas fixadas em `pyproject.toml` e versões resolvidas em `uv.lock`.
- `src/embeddings.py` implementa o adaptador; `tests/test_embeddings.py` executou 17 testes unitários, todos aprovados.
- A integração Gemini de 2026-12-02 validou cinco vetores de 1.536 dimensões, finitos, não nulos e com norma L2 unitária; D1 e D4 ficaram acima de D2 e D3 no ranking preliminar.
- [Relatório de validação](../validacoes/embeddings-gemini-2026-12-02.md) com comando, tabela e limites do teste.
- A verificação das chamadas do PGVector foi feita no código-fonte da versão instalada, sem criar ou alterar collections.

## ADRs relacionados

- Relaciona-se com [ADR-0004](0004-provedor-e-modelos-gemini.md) — seleciona Google Gemini e os modelos.
- Relaciona-se com [ADR-0005](0005-persistencia-inicial-com-pgvector.md) — seleciona LangChain PGVector como persistência A do MVP; Psycopg/SQL permanece evolução futura.
- Relaciona-se com [ADR-0006](0006-dimensao-e-busca-vetorial.md) — define dimensão 1.536, normalização L2 e busca por cosseno.
- Relaciona-se com [ADR-0007](0007-reingestao-por-substituicao-integral.md) — define o ciclo de vida da collection dedicada.
