# Architecture Decision Records

Este diretório registra decisões arquiteturais relevantes do projeto em documentos Markdown concisos e focados em uma decisão coerente. O formato segue a abordagem leve de Michael Nygard — contexto, decisão e consequências — ampliada com critérios, alternativas, riscos e evidências.

## Índice

Os ADRs abaixo foram elaborados ou revisados entre 2026-11-28 e 2026-12-02. Quando a data explícita da decisão não existe, registra-se a data do primeiro commit que a implementou; eventuais lacunas de motivação ou comparação ficam marcadas como pendentes, sem invalidar decisões aprovadas.

| Identificador | Decisão | Status | Data | Evidências |
| --- | --- | --- | --- | --- |
| [ADR-0001](0001-gerenciamento-local-de-credenciais.md) | Manter credenciais locais fora do versionamento | Accepted | 2025-08-28 | Motivação histórica pendente |
| [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) | Limitar a implementação ao RAG mínimo via CLI | Accepted | 2026-11-28 | Validada; sem pendências para a diretriz |
| [ADR-0003](0003-gerenciamento-do-ambiente-e-dependencias.md) | Padronizar ambiente e dependências com uv, preservando pip | Accepted | 2026-11-21; formalizada em 2026-11-24 | Comparação histórica de ferramentas pendente |
| [ADR-0004](0004-provedor-e-modelos-gemini.md) | Usar Gemini para chat e embeddings | Accepted | 2026-11-28 | Comparação de candidatos e resultados reproduzíveis pendentes |
| [ADR-0005](0005-persistencia-inicial-com-pgvector.md) | Usar PGVector do LangChain na persistência inicial | Accepted | 2026-12-01 | Schema real do banco pendente de inspeção |
| [ADR-0006](0006-dimensao-e-busca-vetorial.md) | Fixar embeddings em 1.536 dimensões e iniciar com busca exata | Accepted | 2026-12-01 | Integração e benchmark do projeto pendentes |
| [ADR-0007](0007-reingestao-por-substituicao-integral.md) | Substituir integralmente a collection em cada ingestão | Accepted | 2026-12-01 | Teste de reingestão e falhas pendente |
| [ADR-0008](0008-adaptador-compartilhado-de-embeddings.md) | Centralizar o contrato de embeddings em adaptador próprio | Accepted | 2026-12-02 | Adaptador implementado; 17 testes e integração Gemini aprovados |

## Como registrar uma decisão

1. Escolha uma decisão arquitetural relevante e descreva uma decisão por ADR.
2. Copie [`0000-template.md`](0000-template.md) para um novo arquivo.
3. Use o próximo número sequencial disponível e um título curto em `kebab-case`, por exemplo: `0001-titulo-da-decisao.md`.
4. Registre a data explícita da decisão; se ela não estiver documentada, use a data do primeiro commit que implementou a decisão e cite esse commit em “Referências e evidências”.
5. Mantenha o status `Proposed` enquanto a decisão estiver em discussão. Use `Accepted` somente após aprovação explícita.
6. Inclua as alternativas e os trade-offs realmente considerados; quando a decisão delimitar escopo ou excluir práticas, registre também “O que não fazer”. Não invente alternativas, evidências ou decisões; lacunas devem ser marcadas como pendentes de evidências.
7. Atualize este índice sempre que um ADR for criado ou seu status mudar.

## Numeração e nomes

- Use quatro dígitos, começando em `0001` para o primeiro ADR de decisão.
- Numere conforme a sequência existente; não reutilize identificadores, mesmo que um ADR seja rejeitado ou substituído.
- Use nomes de arquivo no formato `NNNN-titulo-em-kebab-case.md`.
- O identificador `0000` é reservado ao template e não representa uma decisão.
- `0001-titulo-da-decisao.md` é apenas um exemplo do padrão de nome; não é um ADR criado.

## Status

- **Proposed:** decisão em discussão; ainda não aprovada.
- **Accepted:** decisão aprovada e vigente.
- **Rejected:** alternativa ou proposta avaliada e rejeitada.
- **Deprecated:** decisão que deixou de ser recomendada, mas não foi formalmente substituída.
- **Superseded:** decisão substituída por outro ADR.

## Preservação do histórico

Um ADR aceito registra o contexto e a decisão daquele momento. Não o reescreva para acomodar uma decisão posterior. Registre a nova decisão em outro ADR, indique que ela substitui a anterior e atualize o status e os links deste índice sem alterar o conteúdo histórico do ADR aceito.

## Escopo documental

Este diretório contém somente registros formais de decisões arquiteturais do projeto. Use ADRs para registrar decisões e suas consequências, não como histórico cronológico de atividades.

## Segurança

Não registre chaves, tokens, senhas, credenciais, valores de arquivos `.env` ou conteúdo confidencial. Referencie apenas documentação e evidências que possam ser compartilhadas com segurança.

## Referência

Michael Nygard, [Documenting Architecture Decisions](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions).
