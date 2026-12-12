# Architecture Decision Records

Este diretório adota o [ADR Standard 1.0.0](https://github.com/d3vcs/adr-standard/blob/5ad551b30f3224d79705d54a001285218df4859c/ADR_STANDARD.md). O padrão é a fonte normativa para identidade, estrutura e evolução dos registros; o idioma estrutural escolhido é português brasileiro.

Cada ADR registra uma decisão arquitetural relevante, seu contexto e consequências. O índice é um catálogo; o próprio ADR é a fonte do status.

## Índice

| Identificador | Decisão | Status | Data | Evidências |
| --- | --- | --- | --- | --- |
| [ADR-0001](0001-gerenciamento-local-de-credenciais.md) | Manter credenciais locais fora do versionamento | Aceito | 2026-12-01 | Evidência de aprovação pendente |
| [ADR-0002](0002-escopo-minimo-da-aplicacao-rag.md) | Limitar a implementação ao RAG mínimo via CLI | Aceito | 2026-12-01 | Validada pelo responsável |
| [ADR-0003](0003-gerenciamento-do-ambiente-e-dependencias.md) | Padronizar ambiente e dependências com uv, preservando pip | Aceito | 2026-12-01 | Evidência de aprovação pendente |
| [ADR-0004](0004-provedor-e-modelos-gemini.md) | Usar Gemini para chat e embeddings | Aceito | 2026-12-01 | Evidência de aprovação pendente de identificação |
| [ADR-0005](0005-persistencia-inicial-com-pgvector.md) | Usar PGVector do LangChain na persistência inicial | Aceito | 2026-12-01 | Validada pelo responsável; schema e persistência verificados em 2026-12-12 |
| [ADR-0006](0006-dimensao-e-busca-vetorial.md) | Fixar embeddings em 1.536 dimensões e iniciar com busca exata | Aceito | 2026-12-01 | Validada pelo responsável; benchmark pendente |
| [ADR-0007](0007-reingestao-por-substituicao-integral.md) | Substituir integralmente a collection em cada ingestão | Aceito | 2026-12-01 | Validada pelo responsável; reingestão verificada em 2026-12-12 |
| [ADR-0008](0008-adaptador-compartilhado-de-embeddings.md) | Centralizar o contrato de embeddings em adaptador próprio | Aceito | 2026-12-05 | Aprovada pelo responsável; adaptador validado |
| [ADR-0009](0009-diagnosticos-completos-de-falhas.md) | Registrar diagnósticos completos de falhas técnicas | Aceito | 2026-12-12 | Logging do provedor Gemini implementado; cobertura restante pendente |

Os status preexistentes dos ADRs 0001, 0003 e 0004 foram preservados na adequação documental; a aprovação rastreável precisa ser localizada ou ratificada. A data de implementação, isoladamente, não comprova aprovação nem a data efetiva da decisão.

## Como registrar uma decisão

1. Consulte a versão adotada do padrão e escolha uma decisão arquitetural relevante.
2. Copie [`0000-template.md`](0000-template.md) para o próximo identificador disponível, no formato `NNNN-titulo-curto.md`, em kebab-case ASCII.
3. Registre data e status conforme a origem da proposta ou decisão. Em retrospectivas, identifique aproximações, evidências e incertezas; não apresente a data de implementação como prova de aprovação.
4. Use **Proposto** até haver aprovação rastreável por responsável competente. Distinga aprovação, implementação, validação e publicação.
5. Acrescente critérios, alternativas realmente consideradas, limites, riscos, evidências e relações quando úteis. Não invente contexto, aprovação ou resultados.
6. Atualize este índice e, quando necessário, as relações e a vigência dos registros envolvidos.

## Status e evolução

- **Proposto:** proposta ainda não aceita.
- **Aceito:** decisão autorizada no escopo e contexto de vigência definidos.
- **Rejeitado:** proposta rejeitada por autoridade competente.
- **Descontinuado:** decisão que não orienta novas implementações; explicitar eventuais restrições legadas.
- **Substituído:** decisão integralmente substituída por ADR aceito.

Preserve o significado histórico de decisões aceitas. Mudanças materiais exigem novo ADR. Substituições integrais ou parciais exigem relações recíprocas; nas parciais, indique o recorte substituído e o que permanece vigente. Correções documentais e notas datadas seguem as condições da norma adotada.

## Segurança

Não registre chaves, tokens, senhas, credenciais, valores de arquivos `.env` ou conteúdo confidencial. Referencie apenas documentação e evidências que possam ser compartilhadas com segurança.
