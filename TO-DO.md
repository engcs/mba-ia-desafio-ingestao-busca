# TO-DO

Registro do que já está preparado e das etapas restantes para concluir e validar o fluxo mínimo de RAG via CLI definido no README.

## Concluído

- [x] Disponibilizar `.env.example` com as variáveis de configuração e os modelos Gemini selecionados, com instruções de configuração no README.
- [x] Configurar no Docker Compose o PostgreSQL com pgVector, volume persistente e bootstrap automático da extensão `vector`.
- [x] Carregar `.env` e ler `PDF_PATH` em `src/ingest.py`.
- [x] Definir em `src/search.py` o template do prompt, com a regra de usar somente o contexto e o texto de fallback exigido.

## Implementação

- [ ] Completar o carregamento e a validação da configuração necessária para PDF, PostgreSQL/pgVector e modelos Gemini nos scripts.
- [ ] Definir o comportamento para reingestões, falhas parciais, lotes e metadados antes de completar a persistência.
- [ ] Implementar `src/ingest.py`: carregar o PDF, dividi-lo em chunks de 1000 caracteres com overlap de 150, gerar embeddings e persistir os vetores no pgVector.
- [ ] Implementar `src/search.py`: vetorizar a pergunta, recuperar os 10 resultados mais relevantes e montar a solicitação com o contexto recuperado.
- [ ] Implementar `src/chat.py`: receber perguntas pela CLI, chamar o fluxo de busca e apresentar a resposta.

## Validação e documentação

- [ ] Iniciar o banco e confirmar que o bootstrap instalou a extensão `vector`.
- [ ] Validar a ingestão do PDF e a persistência dos vetores no PostgreSQL com pgVector.
- [ ] Validar consultas respondíveis e perguntas sem resposta no contexto, incluindo o fallback esperado.
- [ ] Executar e validar o fluxo completo conforme a ordem de execução documentada no README.
- [ ] Atualizar o estado da implementação e as instruções do README somente após a validação ponta a ponta.
