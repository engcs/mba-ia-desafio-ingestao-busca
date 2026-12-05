# TO-DO

Registro das decisões, pré-requisitos e etapas restantes para concluir e validar o fluxo mínimo de RAG via CLI definido no README. Os contratos de dados e operação estão em [`docs/contratos/`](docs/contratos/README.md); as decisões arquiteturais estão em [`docs/adr/`](docs/adr/README.md).

## Fase 1 — decisões e preparação

- [x] Disponibilizar `.env.example` com as variáveis de configuração e os modelos Gemini selecionados, com instruções de configuração no README.
- [x] Configurar no Docker Compose o PostgreSQL com pgVector, volume persistente e bootstrap automático da extensão `vector`.
- [x] Carregar `.env` e ler `PDF_PATH` em `src/ingest.py`.
- [x] Definir em `src/search.py` o template do prompt, com a regra de usar somente o contexto e o texto de fallback exigido.
- [x] Definir PGVector como persistência inicial, dimensão 1.536 com distância por cosseno e busca exata, e substituição integral da collection dedicada.
- [x] Documentar os contratos lógico e operacional, incluindo o mapeamento ORM esperado e o contrato do adaptador compartilhado de embeddings.

## Fase 2 — resolver compatibilidade e configuração

- [x] Aprovar o adaptador compartilhado de embeddings, independente da persistência, no ADR-0008 após confirmar o comportamento das versões fixadas.
- [x] Implementar `src/embeddings.py` para solicitar dimensão 1.536 e as tarefas explícitas, validar saídas e normalizar vetores em L2.
- [x] Executar 17 testes unitários do adaptador sem chamadas à API; todos aprovados.
- [x] Validar o adaptador com Gemini real usando quatro textos sintéticos e uma consulta; os cinco vetores passaram pelos critérios estruturais e D1/D4 superaram D2/D3.
- [x] Confirmar no código-fonte a compatibilidade do adaptador com as chamadas padrão do `langchain-postgres==0.0.15`, sem criar ou alterar collections.
- [ ] Completar o carregamento e a validação das configurações restantes de PDF, PostgreSQL/pgVector e modelo de chat; o adaptador já carrega `GOOGLE_EMBEDDING_MODEL` sem expor valores secretos.

## Fase 3 — implementar o fluxo mínimo

- [x] Implementar e testar as pré-condições iniciais da ingestão em `src/ingest.py`: verificar configurações requeridas e se `PDF_PATH` aponta para um arquivo, sem ler seu conteúdo nem acessar serviços externos (6 testes unitários aprovados).
- [x] Carregar páginas com `PyPDFLoader`, ignorar páginas em branco, preservar `source`/`page` e rejeitar PDFs sem texto extraível; os testes unitários simulados passaram.
- [ ] Executar a leitura local do PDF configurado; a tentativa parou na pré-validação por falta de `PDF_PATH`, `DATABASE_URL` e `PG_VECTOR_COLLECTION_NAME` no ambiente.
- [ ] Dividir páginas em chunks de 1.000 caracteres com overlap de 150, atribuir `chunk_index`, gerar embeddings válidos e substituir o conteúdo da collection dedicada via PGVector.
- [ ] Implementar `src/search.py`: gerar o embedding de consulta com dimensão, normalização e tipo de tarefa corretos; recuperar até 10 resultados por cosseno e montar a solicitação com o contexto.
- [ ] Implementar `src/chat.py`: receber perguntas pela CLI, chamar o fluxo de busca e apresentar a resposta.
- [ ] Tratar e reportar falhas sem indicar sucesso quando a geração de embeddings ou a persistência falhar; manter explícito que a substituição da collection não é atômica.

## Fase 4 — validar o banco e o comportamento

- [ ] Iniciar o banco e confirmar que o bootstrap instalou a extensão `vector`.
- [ ] Inspecionar o schema físico do PostgreSQL e compará-lo ao mapeamento ORM esperado documentado em `docs/contratos/dados.md`.
- [ ] Validar o schema do PostgreSQL e a persistência após a implementação da ingestão; a validação do adaptador Gemini foi concluída na Fase 2.
- [ ] Validar a ingestão e a reingestão da collection dedicada em ambiente de teste, incluindo falhas antes e depois da exclusão.
- [ ] Validar consultas respondíveis e perguntas sem resposta suficiente no contexto, incluindo o fallback literal esperado.
- [ ] Executar e validar o fluxo completo conforme a ordem de execução documentada no README.
- [x] Atualizar o README para registrar o adaptador e seus resultados sem declarar funcional o fluxo RAG completo.
- [ ] Atualizar as instruções finais do README após a validação ponta a ponta do fluxo RAG.
