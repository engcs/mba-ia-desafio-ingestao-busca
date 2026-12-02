# ADR-0001: Manter credenciais locais fora do versionamento

- **Data da decisão:** 2025-08-28 (data do primeiro commit que implementou a exclusão de `.env`, `c73f361`; a data da deliberação não está registrada).
- **Elaborado retrospectivamente em:** 2026-11-28
- **Status:** Accepted

## Contexto e problema

A aplicação usa configuração local para conectar-se a serviços externos. O repositório de referência já continha um `.env.example`, dependência `python-dotenv` e exclusão de `.env` pelo `.gitignore`. A documentação do fork passou a instruir explicitamente que o arquivo local não seja versionado e que chaves de API não sejam compartilhadas.

## Requisitos e critérios de decisão

- Não incluir valores de credenciais nos arquivos versionados.
- Permitir que cada ambiente forneça sua configuração local.
- Disponibilizar um template sem valores secretos para orientar a configuração.

## Alternativas consideradas

**Pendente de evidências:** os artefatos versionados não identificam alternativas de gerenciamento de credenciais que tenham sido avaliadas nem registram comparação com mecanismos centralizados. Não se presume que opções específicas tenham sido consideradas.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| Alternativas históricas de gerenciamento | Pendente de evidências | Pendente de evidências | A comparação original não pode ser reconstruída sem especulação |

## Decisão adotada

Manter `.env` como configuração local ignorada pelo Git, fornecer `.env.example` sem valores secretos e orientar que credenciais não sejam versionadas nem compartilhadas.

## O que não fazer

- Não versionar `.env`, chaves ou outros valores de credenciais.
- Não inserir valores secretos em documentação ou exemplos versionados.
- Não tratar a regra de ignore do Git como substituta de controles de acesso e proteção local.

## Justificativa

A regra está explícita na documentação atual do projeto, e o `.gitignore` já a implementava no commit `c73f361`. A data usada neste ADR é a do primeiro commit de implementação, não uma data deliberativa confirmada. A motivação histórica original não foi recuperada; este ADR não atribui justificativas além do objetivo documentado de não versionar credenciais.

## Consequências

### Positivas

- Valores locais não são incluídos no versionamento no fluxo normal de Git, desde que a regra de ignore seja respeitada.
- Um template versionável pode descrever as variáveis necessárias sem conter seus valores secretos.

### Negativas

- Cada ambiente precisa configurar seus próprios valores localmente.
- A regra de ignore, por si só, não impede a inclusão forçada de um arquivo nem substitui controles de acesso, rotação ou armazenamento seguro local.

## Limitações e riscos conhecidos

- A evidência sustenta o uso de `.env` local para este projeto; não documenta um mecanismo de gerenciamento de segredos para CI ou produção.
- Não foi feita auditoria do conteúdo de arquivos locais de credenciais como parte deste ADR.

## Condições que justificariam uma revisão futura

- Implantação em CI, produção ou ambiente multiusuário que exija armazenamento centralizado e controle de acesso a segredos.
- Mudança do método de configuração que torne inadequado o uso de `.env` local.

## Referências e evidências

- Baseline do desafio: `dba3926db2ef4b985569c51d5c8ace6e2c571b06` (2026-09-08), no qual `.gitignore` já excluía `.env` e existia `.env.example`.
- Commit `c73f361` (2025-08-28): primeiro commit que implementa a exclusão de `.env` pelo `.gitignore`.
- `README.md`, seção “Configuração do `.env`”; a instrução explícita de não versionar o arquivo consta na alteração `d03ae93` (data de autoria: 2026-11-21).
- `src/ingest.py` usa `python-dotenv` para carregar configuração; a função de ingestão permanece incompleta.
- **Pendente de evidências:** motivação histórica original da adoção da política; o histórico comprova sua implementação, não a deliberação que a originou.

## ADRs relacionados

- [ADR-0003](0003-gerenciamento-do-ambiente-e-dependencias.md) — gerenciamento do ambiente e das dependências.
- [ADR-0004](0004-provedor-e-modelos-gemini.md) — provedor e modelos que usam configuração local.
