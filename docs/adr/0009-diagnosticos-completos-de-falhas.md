# ADR-0009: Registrar diagnósticos completos de falhas técnicas

- **Status:** Aceito
- **Data:** 2026-12-12

## Contexto

Na primeira execução supervisionada com Gemini, a exceção do provedor foi convertida em uma mensagem genérica sem preservar o diagnóstico, impedindo identificar a causa. O projeto precisa manter mensagens concisas para a CLI sem descartar os detalhes técnicos necessários para investigar falhas.

O fluxo atual é uma aplicação local via CLI, conforme o [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md). Não há requisito de exportação de telemetria, correlação distribuída ou métricas operacionais que justifique adicionar uma infraestrutura de observabilidade ao MVP.

Decisão aprovada pelo responsável pelo projeto em 2026-12-12.

## Decisão

Quando uma falha técnica for capturada ou convertida em uma exceção da aplicação, registrar localmente o diagnóstico completo: traceback, tipo, mensagem técnica e cadeia de causas/contexto. Ao propagar uma exceção encapsulada, preservar sua causa; não descartar o traceback ou a mensagem original por meio de supressão genérica.

As mensagens apresentadas ao usuário podem permanecer concisas, desde que o diagnóstico completo esteja disponível no log. Redigir credenciais identificáveis, como chaves de API, tokens, senhas e cabeçalhos de autenticação; não ocultar o restante da mensagem técnica apenas por ser fornecida pelo provedor. Não acrescentar credenciais nem payloads completos de requisição ao log.

Usar o módulo padrão `logging` para os diagnósticos locais do MVP. Não adotar OpenTelemetry, SDKs de exportação ou coletores nesta etapa: eles não são necessários para preservar tracebacks e não há backend ou requisito operacional que justifique sua configuração.

## Consequências

- A causa de falhas externas pode ser investigada sem substituir o diagnóstico por uma mensagem genérica.
- A camada de CLI pode continuar apresentando mensagens curtas, separadas do diagnóstico técnico.
- A implementação de `src/embeddings.py` registra tracebacks completos para falhas nas chamadas de embeddings do Gemini e redige padrões conhecidos de credenciais. A cobertura dessa redação não detecta todo segredo arbitrário.
- A aplicação ainda precisa aplicar esta política aos demais limites que capturem ou convertam falhas técnicas; a decisão não afirma que toda a cobertura já foi implementada.
- O MVP não oferece correlação distribuída, exportação centralizada ou painéis de telemetria.

## Alternativas consideradas

- **Manter somente mensagens sanitizadas:** não adotada, pois pode ocultar a causa técnica necessária ao diagnóstico.
- **Registrar a cadeia completa com `logging` e redação de credenciais identificáveis:** adotada por atender ao diagnóstico local sem adicionar dependências ou serviços.
- **Instrumentar com OpenTelemetry e exportar sinais:** não adotada no MVP; será reconsiderada se houver necessidade de correlacionar múltiplos processos ou serviços, exportar telemetria ou operar métricas e alertas.

## Quando reconsiderar

- O fluxo passar a envolver múltiplos processos ou serviços que exijam correlação de uma operação ponta a ponta.
- Surgir requisito operacional de exportar logs, traces ou métricas para um backend, ou de criar painéis e alertas.
- Evidência concreta mostrar que a redação atual expõe credenciais ou que a política omite detalhes necessários para diagnosticar falhas.

## Referências e evidências

- A orientação do responsável pelo projeto nesta conversa, em 2026-12-12, estabeleceu a necessidade de registrar diagnósticos completos como política do projeto.
- Commit `d349cc5`: implementação de logging de tracebacks do provedor Gemini e preservação da cadeia de exceções.
- `src/embeddings.py`, `src/ingest.py`, `tests/test_embeddings.py` e `tests/test_ingest.py`.
- 74 testes automatizados passaram após a implementação do logging; os testes relevantes usam provedor simulado, sem chamada real ao Gemini.
- [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) — limita o projeto ao RAG mínimo via CLI e requer justificativa para componentes adicionais.

## ADRs relacionados

- Relaciona-se com [ADR-0001](0001-gerenciamento-local-de-credenciais.md) — protege credenciais locais e impede sua exposição em artefatos versionados.
- Relaciona-se com [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) — delimita a aplicação à CLI e restringe componentes sem necessidade demonstrada.
- Relaciona-se com [ADR-0008](0008-adaptador-compartilhado-de-embeddings.md) — define o adaptador em que o logging do Gemini está implementado.
