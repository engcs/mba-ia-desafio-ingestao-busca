# ADR-0004: Usar Gemini para chat e embeddings

- **Status:** Aceito
- **Data:** 2026-12-01

## Contexto

O desafio requer um modelo de linguagem para responder perguntas e um modelo de embeddings para a busca, mas não fixa provedor ou modelos. O README do baseline apresentava OpenAI e Gemini como opções. Em 2026-11-28, o README e o template de configuração do projeto passaram a registrar a escolha do Google e de modelos específicos.

O registro foi elaborado retrospectivamente em 2026-11-28. A evidência da aprovação mencionada neste registro permanece pendente de identificação.

## Requisitos e critérios de decisão

- Selecionar um modelo de chat e um modelo de embeddings para o fluxo RAG.
- Usar modelos disponíveis e compatíveis com o adaptador LangChain utilizado no projeto.
- Considerar que modelos, cotas, disponibilidade e condições comerciais podem mudar.

Os artefatos versionados confirmam a seleção, mas não comprovam testes de integração nem preservam uma matriz formal de critérios ou resultados comparativos entre modelos.

## Alternativas consideradas

O README do baseline lista OpenAI e Gemini como opções, mas os artefatos do projeto não registram quais alternativas foram efetivamente avaliadas nem uma comparação entre elas.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| Comparação entre provedores ou modelos | Não documentados | Não documentados | Pendente de evidências; a seleção registrada permanece vigente |

## Decisão

Usar `gemini-3.5-flash-lite` como LLM de chat e `gemini-embedding-001` para embeddings, por meio do adaptador `langchain-google-genai`.

## O que não fazer

- Não enviar documentos confidenciais pela faixa gratuita sem avaliar previamente as condições de tratamento de dados.
- Não tratar disponibilidade, gratuidade ou cotas atuais como garantias permanentes.
- Não trocar o modelo de embeddings sem verificar dimensões e planejar a recriação da collection e a reingestão quando necessário.
- Não considerar a configuração documentada como prova de que os scripts já integram os modelos.

## Justificativa

O README e o `.env.example` versionados registram a seleção dos modelos e a disponibilidade consultada na faixa gratuita. Os documentos não demonstram que gratuidade, cota ou outro critério tenha sido a razão determinante para escolher esses IDs em detrimento de alternativas.

## Consequências

### Positivas

- O provedor e os modelos selecionados estão explícitos no template de configuração e na documentação.
- A configuração fica explícita e pode ser validada antes da integração funcional nos scripts.

### Negativas

- O projeto depende da API, da disponibilidade, das cotas e das condições do Google.
- A documentação informa que o conteúdo enviado na faixa gratuita pode ser usado pelo Google para melhorar produtos; não há evidência de aprovação para enviar documentos confidenciais.
- A troca do modelo de embeddings pode exigir recriar a collection e reingerir os dados se as dimensões forem incompatíveis.

## Limitações e riscos conhecidos

- A faixa gratuita, a disponibilidade dos modelos e as condições de tratamento de dados podem mudar.
- A seleção está documentada, mas em 2026-11-28 a integração nos scripts do projeto ainda estava pendente; `src/ingest.py`, `src/search.py` e `src/chat.py` não implementavam o fluxo completo.
- Não há metas de desempenho ou resultados comparativos versionados para qualidade, latência ou custo total.

## Condições que justificariam uma revisão futura

- Mudança de cotas, preços, disponibilidade, termos ou tratamento de dados.
- Descontinuação dos modelos ou incompatibilidade com a versão do adaptador.
- Resultados de qualidade, latência ou custo que não atendam ao fluxo do desafio.
- Alteração do modelo de embeddings que exija rever a estrutura ou o ciclo de vida da collection.

## Referências e evidências

- Baseline `dba3926db2ef4b985569c51d5c8ace6e2c571b06`: o desafio não fixa modelos e lista provedores disponíveis.
- Commit `7516ad4` (2026-11-28): configura os modelos Gemini no `.env.example`.
- Commit `5ab3a4a` (2026-11-28): documenta a seleção, a faixa gratuita, a privacidade e a incompatibilidade potencial de dimensões.
- `README.md`, seções “Escolha dos modelos” e “Configuração do `.env`”; `.env.example`; `pyproject.toml`.
- **Pendente de evidências:** comparação entre modelos/provedores e resultados reproduzíveis de testes de integração. A seleção está aprovada; esses dados não foram usados para inventar justificativas comparativas.

## ADRs relacionados

- Relaciona-se com [ADR-0001](0001-gerenciamento-local-de-credenciais.md) — configuração e credenciais locais.
- Relaciona-se com [ADR-0003](0003-gerenciamento-do-ambiente-e-dependencias.md) — dependências e versão do adaptador.
