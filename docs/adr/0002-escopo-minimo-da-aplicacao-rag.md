# ADR-0002: Limitar a implementação ao RAG mínimo via CLI

- **Data da decisão:** 2026-11-28
- **Validação:** Validada pelo responsável pelo projeto em 2026-11-28
- **Elaborado retrospectivamente em:** 2026-11-28
- **Status:** Accepted

## Contexto e problema

O desafio define um fluxo de ingestão de PDF, busca semântica e interação via CLI, usando Python, LangChain, PostgreSQL e pgVector. A implementação deve atender a esse contrato sem incorporar componentes ou capacidades que não sejam exigidos ou justificados por uma necessidade concreta do projeto.

## Requisitos e critérios de decisão

- Preservar a stack, a estrutura e o comportamento definidos no README do desafio.
- Manter o fluxo de ingestão, recuperação semântica e geração de resposta via CLI.
- Preservar a regra de responder somente com base no contexto e o fallback textual exigido.
- Adicionar componentes, dependências ou interfaces somente quando necessários para cumprir os requisitos ou uma necessidade aprovada.
- Validar o fluxo em etapas e ponta a ponta antes de documentá-lo como funcional.

## Alternativas consideradas

A alternativa adotada é a implementação direta do fluxo exigido via CLI. Interfaces web/API, agentes, LangGraph, filas distribuídas e outras camadas de orquestração ficam fora do escopo atual; não há requisito do desafio que as solicite.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| RAG mínimo via CLI | Atende ao fluxo e à interface requeridos; mantém os componentes alinhados ao objetivo do desafio | Não oferece interfaces ou capacidades além das requeridas | Adotada |
| Acrescentar web/API, agentes, LangGraph ou orquestração adicional | Benefício específico não requerido pelo desafio | Acrescenta escopo e componentes sem necessidade demonstrada | Fora do escopo até que surja requisito ou justificativa aprovada |

## Decisão adotada

A implementação deverá permanecer limitada ao fluxo mínimo de RAG via CLI:

1. Usar a stack e a persistência exigidas pelo desafio.
2. Manter ingestão, busca e chat nos pontos de entrada previstos no projeto.
3. Recuperar e responder conforme o prompt, os limites de contexto e o fallback definidos no README; não ampliar nem enfraquecer essas regras.
4. Não introduzir web/API, agentes, LangGraph, filas, serviços adicionais ou outra tecnologia de persistência sem requisito explícito ou necessidade técnica demonstrada e aprovada.
5. Manter as alterações incrementais e validar ingestão, persistência, busca e chat antes de ampliar o escopo.

## O que não fazer

- Não adicionar extensões arquiteturais apenas por preferência ou possibilidade técnica.
- Não alterar o contrato obrigatório do prompt, o fallback ou a interface CLI.
- Não declarar metas de desempenho, escala ou disponibilidade que o desafio não estabelece.

## Justificativa

O README do desafio já define a interface, a stack e o comportamento funcional necessários. A diretriz foi validada pelo responsável pelo projeto em 2026-11-28. Não há requisito formal que justifique extensões arquiteturais neste estágio.

## Consequências

### Positivas

- O esforço de implementação fica concentrado nos requisitos obrigatórios.
- Novas dependências e componentes precisam ter uma justificativa verificável.
- As regras originais do prompt e da interface permanecem como limites explícitos da implementação.

### Negativas

- Interfaces e capacidades além da CLI não estarão disponíveis enquanto permanecerem fora do escopo.
- A solução não se destina a satisfazer requisitos multiusuário, distribuídos ou de produção que não constam do desafio.

## Limitações e riscos conhecidos

- Esta diretriz não define metas de latência, volume, concorrência ou disponibilidade; elas não devem ser presumidas nem usadas para justificar componentes sem requisitos adicionais.
- Em 2026-11-28, os scripts de ingestão, busca e chat ainda não implementavam o fluxo completo; o comportamento precisa ser validado durante a implementação.
- Requisitos formais futuros podem exigir revisão desta decisão.

## Condições que justificariam uma revisão futura

- Requisito explícito que não possa ser atendido adequadamente pelo fluxo CLI e pela stack existente.
- Evidência técnica reproduzível de que a arquitetura atual não atende aos requisitos acordados.
- Aprovação de um novo objetivo de produto que amplie o escopo.

## Referências e evidências

- Baseline do desafio: `dba3926db2ef4b985569c51d5c8ace6e2c571b06`, que especifica a stack, o fluxo de RAG, a CLI e as regras do prompt.
- `README.md`, seções “Tecnologias obrigatórias”, “Requisitos” e “Estrutura obrigatória do projeto”.
- `src/ingest.py`, `src/search.py` e `src/chat.py`, que identificam os pontos de entrada previstos; o README registra que o fluxo funcional permanece pendente.
- Validação formal desta diretriz pelo responsável pelo projeto em 2026-11-28.

## ADRs relacionados

- [ADR-0003](0003-gerenciamento-do-ambiente-e-dependencias.md) — gerenciamento do ambiente usado para implementar o fluxo.
- [ADR-0004](0004-provedor-e-modelos-gemini.md) — modelos selecionados para o fluxo RAG.
