# Architecture Decision Records

Este diretório registra decisões arquiteturais relevantes do projeto em documentos Markdown concisos e focados em uma decisão coerente. O formato segue a abordagem leve de Michael Nygard — contexto, decisão e consequências — ampliada com critérios, alternativas, riscos e evidências.

## Índice

Nenhum ADR de decisão foi registrado ainda.

| Identificador | Decisão | Status | Data |
| --- | --- | --- | --- |

## Como registrar uma decisão

1. Escolha uma decisão arquitetural relevante e descreva uma decisão por ADR.
2. Copie [`0000-template.md`](0000-template.md) para um novo arquivo.
3. Use o próximo número sequencial disponível e um título curto em `kebab-case`, por exemplo: `0001-titulo-da-decisao.md`.
4. Registre a data da decisão e mantenha o status `Proposed` enquanto a decisão estiver em discussão. Use `Accepted` somente após aprovação explícita.
5. Inclua no ADR as alternativas e trade-offs realmente considerados. Para seções sem conteúdo aplicável, escreva `Não se aplica` e justifique brevemente; não invente alternativas, evidências ou decisões.
6. Atualize este índice sempre que um ADR for criado ou seu status mudar.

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

## Relação com o diário de bordo

O diário de bordo registra cronologicamente o trabalho, as verificações e os próximos passos. Os ADRs registram decisões arquiteturais, seus motivos e consequências. Os dois são complementares: não use ADR como transcrição de atividades nem diário como substituto do histórico formal de decisões.

## Segurança

Não registre chaves, tokens, senhas, credenciais, valores de arquivos `.env` ou conteúdo confidencial. Referencie apenas documentação e evidências que possam ser compartilhadas com segurança.

## Referência

Michael Nygard, [Documenting Architecture Decisions](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions).
