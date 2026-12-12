# Contrato lógico de dados

## Estado e escopo

Este documento define a forma lógica dos dados do MVP que persistirá os chunks na collection dedicada `PG_VECTOR_COLLECTION_NAME`, usando `PGVector` de `langchain-postgres==0.0.15`.

O contrato lógico está aprovado. O mapeamento abaixo foi inicialmente inferido do ORM da versão fixada e não comprovava a existência física no banco. Em 2026-12-12, a integração criou e inspecionou as tabelas no banco do projeto; confirmou `langchain_pg_embedding.embedding` como `vector(1536)`, `cmetadata` como `jsonb` e a extensão pgvector 0.8.7. A persistência de 67 chunks e a reingestão foram verificadas contra o snapshot real.

## Entidades lógicas

### Collection

Uma collection dedicada reúne os chunks de uma ingestão do PDF configurado em `PDF_PATH`. Cada execução de ingestão substituirá integralmente o conteúdo dessa collection, conforme [ADR-0007](../adr/0007-reingestao-por-substituicao-integral.md).

### Chunk

Cada chunk persistido contém:

| Campo lógico | Tipo e regra | Conteúdo |
| --- | --- | --- |
| `document` | Texto | Texto do chunk, com até 1.000 caracteres e overlap configurado de 150 caracteres entre chunks contíguos da mesma página |
| `embedding` | Vetor de 1.536 valores Float32, normalizado em L2 | Saída do adaptador de embeddings, com dimensão solicitada de 1.536 |
| `source` | Texto | Caminho/identificação do PDF de origem |
| `page` | Inteiro, base zero | Página de origem produzida pelo `PyPDFLoader` |
| `chunk_index` | Inteiro, base zero | Posição do chunk na sequência da ingestão |

`source`, `page` e `chunk_index` são metadados do chunk. A aplicação atribui `chunk_index` global durante a divisão; o splitter não o cria por conta própria. O contrato não define hash de conteúdo, ID estável de documento, tabela própria de documentos nem campos adicionais.

Os offsets de início e fim usados pela opção local `--preview-chunks` servem somente para validar e exibir a correspondência entre o chunk e o texto da página. Eles não integram o objeto de metadados persistido (`cmetadata`).

## Contrato vetorial

| Propriedade | Valor |
| --- | --- |
| Provedor | Google Gemini |
| Modelo | `gemini-embedding-001` |
| Variável de configuração | `GOOGLE_EMBEDDING_MODEL` |
| Dimensionalidade | 1.536 |
| Normalização | L2 local no adaptador; tolerância absoluta da norma unitária: `1e-12` |
| Task type de documentos | `RETRIEVAL_DOCUMENT` |
| Task type de consultas | `RETRIEVAL_QUERY` |
| Métrica de recuperação | Cosseno |
| Batching | Delegado ao `GoogleGenerativeAIEmbeddings` |
| Retry | Política nativa da biblioteca/cliente fixados, inicialmente; sem retry adicional da aplicação |
| Interface | `langchain_core.embeddings.Embeddings` |

A normalização L2 é determinística, é executada localmente e não exige chamadas adicionais à API. Para vetores não nulos, normalizar cada vetor por um escalar positivo não altera matematicamente a similaridade cosseno entre eles. A normalização é uma decisão do contrato da aplicação; não é uma exigência do pgVector, cuja distância por cosseno opera com vetores não normalizados.

O adaptador está implementado em `src/embeddings.py`. Seus 17 testes unitários e a validação real com Gemini aprovaram a dimensão, a integridade estrutural e a norma L2 dos vetores. A validação semântica preliminar também posicionou os dois documentos sobre pgVector acima dos dois distratores. Isso não comprova a persistência ou o schema físico no PostgreSQL.

## Mapeamento ORM esperado

Com `use_jsonb=True`, o ORM de `langchain-postgres==0.0.15` define as seguintes tabelas:

| Tabela ORM | Coluna | Tipo/regra esperados |
| --- | --- | --- |
| `langchain_pg_collection` | `uuid` | UUID, chave primária |
| `langchain_pg_collection` | `name` | Texto, obrigatório e único |
| `langchain_pg_collection` | `cmetadata` | JSON, opcional |
| `langchain_pg_embedding` | `id` | Texto, chave primária; PGVector gera UUIDs em formato textual quando nenhum ID é informado |
| `langchain_pg_embedding` | `collection_id` | UUID, referência a `langchain_pg_collection.uuid`, com exclusão em cascata |
| `langchain_pg_embedding` | `embedding` | pgVector `vector(1536)` quando `embedding_length=1536` for configurado |
| `langchain_pg_embedding` | `document` | Texto, anulável no mapeamento ORM |
| `langchain_pg_embedding` | `cmetadata` | JSONB, anulável |

Os metadados lógicos `source`, `page` e `chunk_index` pertencem ao objeto JSONB `cmetadata`; não são colunas SQL independentes. O ORM define um índice GIN para `cmetadata`. Isso não equivale a um índice vetorial aproximado.

O comprimento `1536` é passado à configuração do `PGVector` para que o tipo seja declarado como `vector(1536)` e rejeite dimensões diferentes. A extensão `vector` é instalada pelo bootstrap do Compose; o schema das tabelas é criado pela integração quando o store é inicializado, se a conta tiver permissão.

## Integridade entre persistência e consulta

- O modelo, a dimensão e a normalização devem ser idênticos para embeddings de chunks e de consultas, conforme o contrato vetorial acima.
- A distância inicial será cosseno, sem índice HNSW ou IVFFlat.
- Uma troca incompatível de modelo ou dimensão requer descartar o conteúdo da collection dedicada e reingeri-lo; não se devem comparar vetores de espaços incompatíveis.

## Verificação e evidência de integração

Em 2026-12-12, foram consultados os catálogos do PostgreSQL após a criação do schema pelo `PGVector`. A collection dedicada recebeu 67 documentos e foi reingerida; após ambas as execuções, a confirmação comparou textos, metadados, dimensões e valores vetoriais ao snapshot. Não houve chamada ao provedor de embeddings durante a persistência.

## Referências

- `langchain-postgres==0.0.15`, definido em `uv.lock` e inspecionado no ambiente local.
- [`PGVector` e seu ORM](https://github.com/langchain-ai/langchain-postgres): definição das tabelas e colunas esperadas.
- [ADR-0005](../adr/0005-persistencia-inicial-com-pgvector.md) — decisão de persistência.
- [ADR-0006](../adr/0006-dimensao-e-busca-vetorial.md) — dimensão e busca vetorial.
- [ADR-0008](../adr/0008-adaptador-compartilhado-de-embeddings.md) — adaptador e contrato vetorial compartilhado.
