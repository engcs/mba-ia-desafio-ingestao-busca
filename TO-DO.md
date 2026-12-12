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

### Modos de ingestão: ordem de entrega

O [contrato dos modos de ingestão](docs/contratos/operacao.md#modos-de-execução-da-ingestão) descreve três modos. `--preview-chunks` é um comando local de diagnóstico, não um quarto modo de ingestão.

1. [x] **Modo de inspeção:** exige somente `PDF_PATH`; valida leitura, ordem e páginas vazias; gera Markdown e compara seus bytes com a extração desta execução. Informa contagens e caminho, depois encerra antes do chunking, embeddings ou banco. Coberto por testes, inclusive falhas e artefato divergente.
   - [x] **Prévia local dos chunks:** `uv run --locked python src/ingest.py --preview-chunks` reutiliza a inspeção e salva `ingest/<nome>.chunks.md` com texto integral, página, índice, intervalos e overlap observado. Valida limites, ordem, metadados, correspondência dos offsets com a página e cobertura de todo o conteúdo não branco. Não chama serviços externos; cobertura sintética e PDF real foram validados.
2. [ ] **Modo supervisionado completo:** reutilizar inspeção e prévia, apresentar ambos os artefatos e exigir aprovação explícita após validar e revisar os chunks. Após a aprovação, continuar com a mesma lista de chunks validada, gerar todos os embeddings e só então persistir via pgVector. A geração em memória, com limite configurável de tokens por minuto, está implementada; a persistência e a validação integrada ainda estão pendentes.
   - [x] **Simulação local:** `--simulate-supervised` solicita aprovação em terminal e encaminha os textos da prévia validada, na mesma ordem, a um provedor fictício em memória. Recusa, cancelamento e execução não interativa impedem a chamada. Não usa Gemini nem banco; não substitui a validação do modo completo.
    - [x] **Modo supervisionado com snapshot local:** `--supervised` exige PDF e configurações Gemini, solicita aprovação antes de criar o adaptador, envia os mesmos chunks na ordem original e grava texto, metadados e vetores num JSON UTC timestampado somente após validar o conjunto completo. Snapshots anteriores não são sobrescritos nem removidos; ficam em `ingest/` para estudo e versionamento. O orçamento `GOOGLE_EMBEDDING_TPM_LIMIT` tem padrão de 25.000 tokens estimados em janela móvel de 60 segundos. Os testes cobrem aprovação, recusa, ordem, dimensões, normalização, espera entre janelas, conteúdo do JSON e preservação de snapshots. Uma tentativa real com 67 chunks foi interrompida em 2026-12-12 por `RESOURCE_EXHAUSTED` (limite de 30.000 TPM); uma execução posterior concluiu 67 embeddings em memória, com estimativa total de 42.242 tokens e espera de 61 segundos entre grupos, mas antecedeu o exportador. Após sua inclusão, uma nova execução real gerou `ingest/document.embeddings.20261212T212751.922329Z.json`, validado com 67 vetores de 1.536 dimensões e norma L2 unitária. Nenhuma dessas execuções acessou o PostgreSQL.
3. [ ] **Modo automático:** somente após validar o supervisionado, oferecer execução não interativa por seleção explícita. A geração dos relatórios poderá ser configurável; suas validações continuarão obrigatórias. Qualquer falha obrigatória bloqueará embeddings e persistência.

Os itens de integração abaixo continuam necessários ao fluxo completo, mas não bloqueiam a inspeção nem a prévia local dos chunks.

### Ingestão: evolução por experimentos

- [x] Implementar e testar as pré-condições iniciais da ingestão em `src/ingest.py`: verificar configurações requeridas e se `PDF_PATH` aponta para um arquivo, sem ler seu conteúdo nem acessar serviços externos (6 testes unitários aprovados).
- [x] Carregar páginas com `PyPDFLoader`, ignorar páginas em branco, preservar `source`/`page` e rejeitar PDFs sem texto extraível; os testes unitários simulados passaram.
- [x] Confirmar a leitura local de um PDF real: 34 de 34 páginas com texto e metadados válidos. A revisão visual das páginas 1, 2, 24 e 34 aprovou a extração nas amostras; isso não valida retrieval nem todas as páginas.
- [x] Experimentar em memória o `RecursiveCharacterTextSplitter`, com `chunk_size=1000` e `chunk_overlap=150` por página: 67 chunks, comprimentos de 429 a 999 caracteres e `source`/`page` preservados em 67/67. O overlap configurado resultou em 104–149 caracteres compartilhados. A revisão visual das amostras aprovou a apresentação; não houve chamada externa nem acesso ao PostgreSQL.
- [x] Integrar a divisão por página com `RecursiveCharacterTextSplitter` em `src/ingest.py`: até 1.000 caracteres, overlap configurado de 150, metadados preservados e `chunk_index` global zero-based. Os testes cobrem limites, ordem, isolamento entre páginas, metadados e falhas; 23 testes de ingestão e 40 testes totais passaram. A validação local direta confirmou 67 chunks para 34 páginas.
- [x] Gerar Markdown textual por página em `ingest/`, sem interpretar tabelas nem sobrescrever arquivo divergente; a extração local de 34 páginas foi conferida e a suíte passou com 45 testes.
- [x] Revisar humanamente o relatório integral dos chunks do PDF real; revisão aprovada pelo responsável. A validação automática cobre estrutura e cobertura de texto, não qualidade semântica.
- [ ] Decidir se títulos de página e sintaxe Markdown devem integrar o texto dos futuros embeddings; os chunks atuais ainda usam o texto extraído diretamente.
- [x] Gerar e validar embeddings após aprovação e preservar o resultado em snapshot JSON timestampado.
- [ ] Persistir embeddings e chunks e substituir o conteúdo da collection dedicada via PGVector.
- [ ] Tratar e reportar falhas sem indicar sucesso quando a geração de embeddings ou a persistência falhar; manter explícito que a substituição da collection não é atômica.

**Hipóteses de evolução, sem bloquear o MVP:** avaliar cada ideia separadamente e adotá-la só se resolver um problema observado.

- **Markdown:** avaliar a representação textual por página e sua relação com os futuros embeddings, sem inferir seções ou tabelas.
- **YAML front matter:** selecionar atributos úteis do documento, definir sua origem e revisão e avaliar como propagá-los aos chunks sem inventar valores.
- **Hashes:** distinguir a versão do PDF original da versão do Markdown revisado e rastrear de onde vieram os chunks, sem pressupor indexação incremental.

### Busca e chat

- [ ] Implementar `src/search.py`: gerar o embedding de consulta com dimensão, normalização e tipo de tarefa corretos; recuperar até 10 resultados por cosseno e montar a solicitação com o contexto.
- [ ] Implementar `src/chat.py`: receber perguntas pela CLI, chamar o fluxo de busca e apresentar a resposta.

## Fase 4 — validar o banco e o comportamento

- [ ] Iniciar o banco e confirmar que o bootstrap instalou a extensão `vector`.
- [ ] Inspecionar o schema físico do PostgreSQL e compará-lo ao mapeamento ORM esperado documentado em `docs/contratos/dados.md`.
- [ ] Validar o schema do PostgreSQL e a persistência após a implementação da ingestão; a validação do adaptador Gemini foi concluída na Fase 2.
- [ ] Validar a ingestão e a reingestão da collection dedicada em ambiente de teste, incluindo falhas antes e depois da exclusão.
- [ ] Validar consultas respondíveis e perguntas sem resposta suficiente no contexto, incluindo o fallback literal esperado.
- [ ] Executar e validar o fluxo completo conforme a ordem de execução documentada no README.
- [x] Atualizar o README para registrar o adaptador e seus resultados sem declarar funcional o fluxo RAG completo.
- [ ] Atualizar as instruções finais do README após a validação ponta a ponta do fluxo RAG.
