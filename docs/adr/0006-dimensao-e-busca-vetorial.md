# ADR-0006: Fixar embeddings em 1.536 dimensões e iniciar com busca exata

- **Status:** Aceito
- **Data:** 2026-12-01

## Contexto

O projeto selecionou `gemini-embedding-001` no ADR-0004. O modelo produz 3.072 dimensões por padrão e permite solicitar dimensões menores. É necessário fixar a dimensão persistida, a métrica de comparação e o uso — ou não — de índices aproximados no MVP.

Decisão validada pelo responsável pelo projeto em 2026-12-01.

## Requisitos e critérios de decisão

- Usar o mesmo modelo, dimensão e normalização para embeddings de documentos e consultas.
- Respeitar o limite de dimensões da coluna e dos índices vetoriais do pgVector utilizado.
- Manter a busca inicial simples, sem declarar metas de latência ou recall que ainda não foram medidas.
- Recriar a collection e reingerir os documentos se uma mudança de modelo ou dimensão tornar os vetores incompatíveis.

## Alternativas consideradas

1. Persistir os 3.072 valores padrão do modelo.
2. Solicitar 1.536 dimensões, uma das dimensões recomendadas na documentação do Gemini.
3. Solicitar 768 dimensões, também recomendadas pelo provedor.
4. Começar com busca exata por cosseno ou introduzir um índice aproximado, como HNSW ou IVFFlat.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| 3.072 dimensões | Usa a saída padrão do modelo | Armazena e compara o dobro de valores em relação a 1.536; excede o limite documentado para índices HNSW/IVFFlat com `vector` | Não adotada |
| 1.536 dimensões | Reduz armazenamento e é recomendada pelo provedor; cabe no limite documentado dos índices aproximados do pgVector | Exige solicitar a dimensão explicitamente e normalizar manualmente a saída de `gemini-embedding-001` | Adotada |
| 768 dimensões | Reduz ainda mais armazenamento; é recomendada pelo provedor | Não há benchmark específico do projeto que justifique preferi-la a 1.536 | Não adotada |
| Busca exata por cosseno | É o comportamento inicial do pgVector sem índice vetorial aproximado | O custo de consulta pode aumentar com o volume de vetores | Adotada inicialmente |
| HNSW ou IVFFlat | Podem reduzir o custo de busca em coleções maiores | Requerem configuração, espaço ou ajuste de parâmetros e validação de recall; não há benchmark do projeto | Adiados |

## Decisão

- Gerar embeddings com `gemini-embedding-001`, solicitando `output_dimensionality=1536`.
- Normalizar manualmente em L2 cada embedding de documento e cada embedding de consulta antes de persistir ou pesquisar, conforme a orientação do provedor para dimensões diferentes de 3.072 nesse modelo.
- Persistir os vetores como `vector(1536)` e comparar por distância de cosseno.
- Iniciar com busca exata, sem índice HNSW ou IVFFlat. Considerar um índice aproximado somente após medir volume, latência e qualidade de recuperação.

## O que não fazer

- Não misturar vetores de modelos, dimensões ou espaços incompatíveis na mesma collection.
- Não presumir que `langchain-google-genai==2.1.9` solicitará 1.536 dimensões automaticamente: o parâmetro é oferecido nos métodos de embedding, enquanto PGVector chama `embed_documents()` e `embed_query()` pela interface padrão.
- Não afirmar que a dimensão ou a normalização foram validadas na integração até testar os dois caminhos — documentos e consultas.
- Não adicionar índice aproximado sem uma necessidade demonstrada e validação apropriada.

## Justificativa

1.536 é uma dimensão recomendada para `gemini-embedding-001` e fica abaixo do limite de 2.000 dimensões documentado pelo pgVector para índices aproximados com o tipo `vector`. Ela atende à decisão de estrutura sem obrigar o MVP a adotar um índice aproximado. A documentação do Google exige normalização manual para as dimensões reduzidas desse modelo.

Não existe benchmark do projeto que demonstre superioridade de 1.536 sobre 768, nem evidência para estabelecer desempenho esperado da busca exata. A decisão fixa uma configuração operacional; não afirma uma medição de qualidade.

## Consequências

### Positivas

- A dimensão do embedding e a definição da coluna ficam explícitas.
- A configuração é compatível com os limites documentados para uma futura avaliação de HNSW ou IVFFlat.
- A busca inicial evita introduzir configuração e métricas de índice antes de haver dados medidos.

### Negativas

- Os vetores reduzidos precisam ser normalizados manualmente.
- A integração padrão precisa de um caminho explícito para solicitar 1.536 dimensões em documentos e consultas.
- A busca exata pode não ser adequada a volumes maiores; isso ainda não foi medido.

## Limitações e riscos conhecidos

- O endpoint de `gemini-embedding-001` limita cada entrada a 2.048 tokens; chunks de 1.000 caracteres ainda precisam ser verificados contra esse limite por token.
- `langchain-google-genai==2.1.9` calcula um tipo de tarefa de consulta em `embed_query()`, mas não o passa ao preparador da requisição. Sem configuração ou adaptação explícita, o preparador pode aplicar `RETRIEVAL_DOCUMENT` também à consulta.
- A versão 2.1.9 recebe `output_dimensionality` nos métodos individuais. A chamada padrão feita pelo PGVector não fornece esse argumento. A forma de garantir as dimensões e os tipos de tarefa corretos permanece pendente de implementação e validação.
- Não há medição de latência, recall ou qualidade com dados do projeto.

## Condições que justificariam uma revisão futura

- Um benchmark reproduzível mostrar que outra dimensão atende melhor aos requisitos.
- A evolução do volume demonstrar necessidade de busca aproximada.
- Mudança do modelo, do limite de dimensões ou das recomendações do provedor.
- Evidência de que a qualidade de recuperação exige alterar métrica ou normalização.

## Referências e evidências

- [Documentação de embeddings do Gemini](https://ai.google.dev/gemini-api/docs/embeddings): dimensões recomendadas, limite de 2.048 tokens por entrada para `gemini-embedding-001` e normalização manual para dimensões reduzidas.
- [Documentação do pgVector 0.8.7](https://github.com/pgvector/pgvector/blob/v0.8.7/README.md): busca exata como padrão e limites de dimensão para índices vetoriais.
- Implementações instaladas de `langchain-postgres==0.0.15` e `langchain-google-genai==2.1.9`, junto às versões fixadas em `uv.lock`.
- **Pendente de evidências:** teste de integração confirmando 1.536 dimensões, normalização e tipos de tarefa nos dois caminhos; benchmark de recuperação do projeto.

## ADRs relacionados

- Relaciona-se com [ADR-0004](0004-provedor-e-modelos-gemini.md) — seleciona `gemini-embedding-001`.
- Relaciona-se com [ADR-0005](0005-persistencia-inicial-com-pgvector.md) — seleciona PGVector para persistência.
- Relaciona-se com [ADR-0007](0007-reingestao-por-substituicao-integral.md) — define a substituição da collection.
