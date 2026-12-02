# TO-DO

Registro das decisões, pré-requisitos e etapas restantes para concluir e validar o fluxo mínimo de RAG via CLI definido no README. Os contratos de dados e operação estão em [`docs/contratos/`](docs/contratos/README.md); as decisões arquiteturais estão em [`docs/adr/`](docs/adr/README.md).

## Fase 1 — decisões e preparação

- [x] Disponibilizar `.env.example` com as variáveis de configuração e os modelos Gemini selecionados, com instruções de configuração no README.
- [x] Configurar no Docker Compose o PostgreSQL com pgVector, volume persistente e bootstrap automático da extensão `vector`.
- [x] Carregar `.env` e ler `PDF_PATH` em `src/ingest.py`.
- [x] Definir em `src/search.py` o template do prompt, com a regra de usar somente o contexto e o texto de fallback exigido.
- [x] Definir PGVector como persistência inicial, dimensão 1.536 com distância por cosseno e busca exata, e substituição integral da collection dedicada.
- [x] Documentar os contratos lógico e operacional, incluindo o mapeamento ORM esperado e as limitações conhecidas do adaptador Gemini.

## Fase 2 — resolver compatibilidade e configuração

- [ ] Definir e testar como solicitar 1.536 dimensões e normalizar embeddings de documentos e consultas com `langchain-google-genai==2.1.9`.
- [ ] Garantir e testar `RETRIEVAL_DOCUMENT` para chunks e `RETRIEVAL_QUERY` para perguntas; a chamada direta atual do adaptador não garante o segundo tipo.
- [ ] Completar o carregamento e a validação das configurações de PDF, PostgreSQL/pgVector e modelos Gemini, sem acessar ou registrar valores secretos.

## Fase 3 — implementar o fluxo mínimo

- [ ] Implementar `src/ingest.py`: carregar o PDF por página, preservar origem e página, dividir em chunks de 1.000 caracteres com overlap de 150, atribuir `chunk_index`, gerar embeddings válidos e substituir o conteúdo da collection dedicada via PGVector.
- [ ] Implementar `src/search.py`: gerar o embedding de consulta com dimensão, normalização e tipo de tarefa corretos; recuperar até 10 resultados por cosseno e montar a solicitação com o contexto.
- [ ] Implementar `src/chat.py`: receber perguntas pela CLI, chamar o fluxo de busca e apresentar a resposta.
- [ ] Tratar e reportar falhas sem indicar sucesso quando a geração de embeddings ou a persistência falhar; manter explícito que a substituição da collection não é atômica.

## Fase 4 — validar o banco e o comportamento

- [ ] Iniciar o banco e confirmar que o bootstrap instalou a extensão `vector`.
- [ ] Inspecionar o schema físico do PostgreSQL e compará-lo ao mapeamento ORM esperado documentado em `docs/contratos/dados.md`.
- [ ] Validar dimensão 1.536, normalização e tipos de tarefa em embeddings de documentos e perguntas.
- [ ] Validar a ingestão e a reingestão da collection dedicada em ambiente de teste, incluindo falhas antes e depois da exclusão.
- [ ] Validar consultas respondíveis e perguntas sem resposta suficiente no contexto, incluindo o fallback literal esperado.
- [ ] Executar e validar o fluxo completo conforme a ordem de execução documentada no README.
- [ ] Atualizar o estado da implementação e as instruções do README somente após a validação ponta a ponta.
