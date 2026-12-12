# ADR-0005: Usar PGVector do LangChain na persistência inicial

- **Status:** Aceito
- **Data:** 2026-12-01

## Contexto

O desafio exige PostgreSQL com pgVector, e o projeto já fixa `langchain-postgres==0.0.15`. É necessário escolher entre usar a integração de vector store do LangChain ou implementar diretamente o acesso e o schema com Psycopg/SQL.

Decisão validada pelo responsável pelo projeto em 2026-12-01.

## Requisitos e critérios de decisão

- Atender à persistência PostgreSQL/pgVector exigida pelo desafio.
- Manter o MVP alinhado ao escopo mínimo de RAG via CLI do ADR-0002.
- Evitar implementar schema, persistência e recuperação próprios enquanto a integração existente atender aos requisitos.
- Tornar explícito que o mapeamento ORM esperado não comprova o schema atualmente existente no banco.

## Alternativas consideradas

1. Usar `PGVector` de `langchain-postgres` como integração inicial.
2. Implementar persistência e consultas vetoriais próprias com Psycopg/SQL; essa alternativa permanece uma possível evolução, não a solução inicial.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| `PGVector` do LangChain | Atende à stack do desafio e fornece a integração com documentos, embeddings e consultas | O schema e o ciclo de vida ficam condicionados à implementação e à versão do pacote; o mapeamento precisa ser verificado no banco | Adotada para o MVP |
| Persistência própria com Psycopg/SQL | Controle direto das instruções SQL e do schema | Exige implementar e manter persistência, consultas e integração vetorial além do fluxo mínimo | Evolução possível, fora da implementação inicial |

## Decisão

O MVP utilizará `PGVector` de `langchain-postgres==0.0.15` para persistir e recuperar chunks no PostgreSQL com pgVector. A collection será dedicada ao projeto e identificada pela configuração `PG_VECTOR_COLLECTION_NAME`.

O contrato lógico e o mapeamento ORM esperado estão descritos em [`docs/contratos/dados.md`](../contratos/dados.md). Na data desta decisão, o mapeamento era uma expectativa da versão instalada e o schema real permanecia pendente de inspeção.

## O que não fazer

- Não implementar tabelas ou consultas vetoriais próprias com Psycopg/SQL no MVP.
- Não tratar as classes ORM do pacote como prova de que suas tabelas já existem no banco.
- Não alterar a tecnologia de persistência sem requisito ou evidência que justifique a revisão.

## Justificativa

`PGVector` atende à tecnologia exigida pelo desafio e permite manter a implementação inicial dentro do fluxo LangChain previsto. A persistência própria ampliaria o trabalho sem requisito atual que a justifique. A escolha não pressupõe que o schema criado pela biblioteca já tenha sido aplicado ou inspecionado no banco.

## Consequências

### Positivas

- A persistência inicial permanece integrada ao fluxo LangChain.
- A collection e o formato lógico dos chunks ficam documentados antes da implementação.
- Uma evolução futura para SQL próprio pode ser avaliada sem apresentá-la como arquitetura já implementada.

### Negativas

- O formato físico depende da versão de `langchain-postgres`.
- O ciclo de vida da collection e as operações do ORM precisam ser considerados nos testes de falha e reingestão.

## Limitações e riscos conhecidos

- Na data da decisão, a existência e o schema das tabelas ORM não tinham sido verificados; a evidência posterior consta abaixo.
- Na data da decisão, o banco não pôde ser inspecionado porque o daemon Docker não estava disponível.
- A compatibilidade direta entre PGVector e o adaptador Gemini para solicitar 1.536 dimensões ainda precisa ser resolvida e validada; ver ADR-0006 e o contrato operacional.

## Condições que justificariam uma revisão futura

- Requisito que não possa ser atendido adequadamente pelo `PGVector` fixado.
- Evidência reproduzível de limitação de schema, consulta ou ciclo de vida que exija controle próprio.
- Mudança aprovada de dependência ou arquitetura.

## Referências e evidências

- README do desafio no baseline `dba3926db2ef4b985569c51d5c8ace6e2c571b06`, que exige PostgreSQL com pgVector e recomenda o uso de `PGVector`.
- `pyproject.toml` e `uv.lock`, que fixam `langchain-postgres==0.0.15`.
- Implementação ORM incluída na distribuição local de `langchain-postgres==0.0.15`; o mapeamento esperado está resumido em [`docs/contratos/dados.md`](../contratos/dados.md).
- **Evidência posterior (2026-12-12):** após correção do conflito de portas local, o schema foi criado e inspecionado no banco do projeto; `vector(1536)`, `jsonb` e persistência via `PGVector.from_embeddings()` foram validados em carga e reingestão de 67 vetores.

## ADRs relacionados

- Relaciona-se com [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) — limita o projeto ao fluxo mínimo de RAG via CLI.
- Relaciona-se com [ADR-0004](0004-provedor-e-modelos-gemini.md) — seleciona os modelos Gemini.
- Relaciona-se com [ADR-0006](0006-dimensao-e-busca-vetorial.md) — define dimensão, normalização e busca vetorial.
- Relaciona-se com [ADR-0007](0007-reingestao-por-substituicao-integral.md) — define o ciclo de vida da collection.
