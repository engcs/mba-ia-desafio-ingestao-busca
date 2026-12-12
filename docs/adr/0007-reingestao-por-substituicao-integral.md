# ADR-0007: Substituir integralmente a collection em cada ingestão

- **Status:** Aceito
- **Data:** 2026-12-01

## Contexto

O MVP precisa definir o que acontece quando o mesmo PDF é ingerido novamente. O fluxo usa uma collection dedicada ao projeto e a integração `PGVector` fixada no ADR-0005.

Decisão validada pelo responsável pelo projeto em 2026-12-01.

## Requisitos e critérios de decisão

- Manter comportamento de reingestão previsível para o fluxo mínimo do desafio.
- Evitar adicionar mecanismos de identidade, comparação de conteúdo ou estado incremental sem requisito atual.
- Tornar explícito o risco de falha durante a substituição da collection.
- Não apagar outros dados ou volumes do banco como parte da ingestão.

## Alternativas consideradas

1. Substituir integralmente a collection dedicada em cada execução.
2. Atualizar ou acrescentar documentos de forma incremental, identificando conteúdo existente.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| Substituição integral | Reexecuções não acumulam chunks antigos; não exige deduplicação nem comparação de conteúdo | Exclui os vetores anteriores e não oferece troca atômica; uma falha posterior à exclusão pode deixar a collection ausente ou vazia; escritas em múltiplas transações poderiam deixá-la incompleta | Adotada para o MVP |
| Ingestão incremental | Pode evitar recalcular e persistir conteúdo inalterado | Exige identidade estável, detecção de mudanças, remoção de chunks obsoletos e tratamento de duplicatas | Fora do escopo atual |

## Decisão

Cada ingestão completa substituirá o conteúdo da collection dedicada `PG_VECTOR_COLLECTION_NAME`. A execução não manterá dados incrementais: os chunks e vetores da ingestão anterior serão descartados.

A implementação não deverá apagar o volume do PostgreSQL nem collections não pertencentes ao fluxo. O comportamento e as consequências de falhas constam em [`docs/contratos/operacao.md`](../contratos/operacao.md).

## O que não fazer

- Não acrescentar ingestão incremental, deduplicação por hash, cache, IDs determinísticos ou tabelas adicionais ao MVP.
- Não declarar que a substituição é atômica.
- Não usar `docker compose down -v` ou apagar o volume do banco para reingerir o PDF.
- Não executar a ingestão contra collections compartilhadas ou alheias ao projeto.

## Justificativa

A substituição integral satisfaz o fluxo de um PDF e uma collection dedicada sem introduzir estado de sincronização. O custo dessa simplicidade é explícito: a API observada do PGVector exclui e confirma a collection antes de recriá-la, portanto a exclusão e a nova carga não formam uma única operação atômica.

## Consequências

### Positivas

- A mesma execução não acumula vetores de ingestões anteriores.
- A lógica inicial não depende de hash, atualização incremental ou IDs estáveis.
- O alcance destrutivo fica limitado à collection dedicada.

### Negativas

- Toda execução refaz a extração e a geração dos embeddings.
- Uma falha após a exclusão pode deixar a collection ausente ou vazia. O caminho `from_embeddings()` insere os embeddings em uma operação transacional; uma carga incompleta exigiria que a implementação dividisse a persistência em várias escritas confirmadas separadamente.
- O acesso pode ficar sem os vetores anteriores enquanto ocorre a substituição.

## Limitações e riscos conhecidos

- A aplicação carrega e valida o snapshot antes de inicializar o PGVector; não há chamada de embeddings durante a persistência. A inicialização do store exclui e confirma a collection anterior antes da escrita dos vetores precomputados.
- Depois que o store é inicializado, a exclusão da collection é confirmada separadamente da criação e da carga. Não há transação que inclua exclusão e persistência completa.
- No caminho `from_embeddings()` utilizado, os vetores são enviados em uma operação `add_embeddings()` e confirmados em uma transação. Se essa operação falhar, a collection nova pode ficar sem os vetores dessa carga; escritas em lotes separados não fazem parte da decisão atual.
- O fluxo atual não implementa trava para execuções concorrentes; o uso previsto é uma execução local controlada.

## Condições que justificariam uma revisão futura

- Necessidade aprovada de atualizar somente documentos alterados.
- Volume ou custo de reprocessamento que justifique sincronização incremental.
- Requisito de disponibilidade que exija estratégia de publicação atômica.
- Requisito de ingestões concorrentes ou multiusuário.

## Referências e evidências

- Implementação instalada de `PGVector` em `langchain-postgres==0.0.15`: `from_embeddings()` usa vetores previamente gerados; `pre_delete_collection=True` exclui e confirma a collection antes de recriá-la e adicionar os vetores.
- [ADR-0005](0005-persistencia-inicial-com-pgvector.md) — integração de persistência escolhida.
- `src/ingest.py` — valida e persiste o snapshot e verifica os dados após a gravação.
- **Evidência posterior (2026-12-12):** o snapshot real de 67 vetores foi persistido e reingerido na collection configurada, confirmando que a carga substitui o conjunto anterior. Falha real depois da exclusão continua sem teste prático, pois pode deixar a collection sem dados; o risco permanece documentado.

## ADRs relacionados

- Relaciona-se com [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) — limita o escopo do MVP.
- Relaciona-se com [ADR-0005](0005-persistencia-inicial-com-pgvector.md) — seleciona PGVector.
- Relaciona-se com [ADR-0006](0006-dimensao-e-busca-vetorial.md) — fixa a dimensão dos vetores.
