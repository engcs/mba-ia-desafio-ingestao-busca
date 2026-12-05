# Validação do adaptador de embeddings Gemini — 2026-12-02

## Escopo

Validação de `src/embeddings.py` com as versões fixadas:

- Python 3.11.14;
- `langchain-core==0.3.74`;
- `langchain-google-genai==2.1.9`;
- `google-ai-generativelanguage==0.6.18`;
- `langchain-postgres==0.0.15`.

O teste real utilizou `gemini-embedding-001`, quatro textos sintéticos em uma chamada a `embed_documents()` e a consulta abaixo em uma chamada a `embed_query()`:

> Como armazenar embeddings no PostgreSQL?

As duas chamadas aos métodos não são interpretadas como contagem de requisições HTTP nem de unidades de cota. Batching e retry permaneceram sob controle da biblioteca/cliente instalados.

## Testes unitários

Comando executado:

```console
uv run --locked python -m unittest discover -s tests -v
```

**Resultado final:** 17 testes executados, 17 aprovados e nenhum falho. Os testes não chamaram a API. Cobriram interface `Embeddings`, configuração do modelo, parâmetros de dimensão e tarefa nos métodos e nos requests Gemini construídos com cliente simulado, normalização e preservação de direção/ordem, entradas vazias, vetores nulos e não finitos, dimensões e quantidades incorretas, falhas sanitizadas do provedor e interface assíncrona herdada.

## Integração real

Os documentos sintéticos foram:

- **D1:** O PostgreSQL permite armazenar vetores utilizando a extensão pgVector.
- **D2:** O Docker permite executar aplicações em containers isolados.
- **D3:** A fotossíntese transforma energia luminosa em energia química.
- **D4:** O pgVector oferece índices HNSW para recuperação vetorial.

Foram retornados cinco embeddings: quatro documentos e uma consulta. Todos tinham exatamente 1.536 dimensões, valores finitos, norma não nula e norma L2 igual a `1.000000000000` na precisão exibida. O cosseno foi calculado localmente.

| Documento | Dimensões | Norma L2 | Similaridade cosseno | Posição |
| --- | ---: | ---: | ---: | ---: |
| D1 | 1536 | 1.000000000000 | 0.754999494 | 1 |
| D2 | 1536 | 1.000000000000 | 0.549102623 | 3 |
| D3 | 1536 | 1.000000000000 | 0.509040236 | 4 |
| D4 | 1536 | 1.000000000000 | 0.706172797 | 2 |

**Integridade estrutural:** aprovada. **Critério semântico preliminar:** aprovado; D1 e D4 ficaram acima de D2 e D3. Esses valores descrevem esta amostra e não são limites universais de aprovação.

Após a chamada real, o construtor do adaptador passou a informar explicitamente `task_type=None` ao criar o componente Google. A versão instalada já tinha esse mesmo valor como padrão; a alteração apenas torna explícita a ausência de um tipo global que pudesse prevalecer sobre as opções de cada método. Os 17 testes foram executados no código final; dois verificam os requests construídos pela versão instalada, incluindo enumeração efetiva do tipo de tarefa e dimensão. A integração não foi repetida porque o comportamento efetivo do cliente permaneceu igual.

## Compatibilidade e limites

A leitura do código-fonte de `langchain-postgres==0.0.15` confirmou que `PGVector.add_texts()` chama `embed_documents(texts)` e `PGVector.similarity_search_with_score()` chama `embed_query(query)` sem argumentos específicos do Gemini. O adaptador implementa esses métodos e encaminha internamente dimensão e tarefa. A verificação não criou, excluiu ou modificou collections.

O teste usou somente textos sintéticos e o serviço de embeddings. Não usou PDF, PostgreSQL, collection ou modelo de chat; portanto, não valida schema físico, persistência nem o fluxo RAG ponta a ponta. Nenhuma credencial foi exibida ou registrada.
