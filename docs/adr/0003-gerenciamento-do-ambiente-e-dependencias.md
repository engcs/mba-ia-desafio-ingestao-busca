# ADR-0003: Padronizar ambiente e dependências com uv, preservando pip

- **Data da decisão:** 2026-11-21 (primeira recomendação documentada); formalizada em configuração e documentação em 2026-11-24.
- **Elaborado retrospectivamente em:** 2026-11-28
- **Status:** Accepted

## Contexto e problema

O baseline do desafio documentava a criação de um ambiente virtual e a instalação por `pip` a partir de `requirements.txt`, sem fixar uma versão específica de Python. Em 2026-11-21, o README do projeto passou a recomendar `uv` e Python 3.11.14, mantendo `pip` como alternativa. Em 2026-11-24, o projeto passou a declarar dependências diretas em `pyproject.toml`, fixar a resolução em `uv.lock` e gerar `requirements.txt` para manter essa alternativa.

## Requisitos e critérios de decisão

- Fixar a versão de Python usada pelo projeto e registrar as dependências diretas e resolvidas.
- Oferecer um fluxo reproduzível para preparar o ambiente.
- Preservar `pip + venv` como alternativa de instalação.
- Manter `requirements.txt` derivado do lockfile, em vez de editá-lo independentemente.

## Alternativas consideradas

O fluxo original `pip + venv` com `requirements.txt` é comprovado pelo baseline e foi mantido como alternativa. O README e os commits versionados registram a adoção de `uv`, mas não uma comparação formal de ferramentas nem seus critérios detalhados.

## Comparação das alternativas e trade-offs

| Alternativa | Benefícios | Custos e trade-offs | Avaliação |
| --- | --- | --- | --- |
| `pip + venv` com `requirements.txt` | Continua disponível como alternativa; compatível com instruções do baseline | O arquivo exportado precisa ser regenerado quando a resolução mudar | Mantido como alternativa |
| `uv` com `pyproject.toml` e `uv.lock` | Declara dependências diretas e fixa a resolução; `uv sync --locked` verifica divergência entre projeto e lockfile | Exige manter o lockfile e regenerar o arquivo exportado para `pip` | Fluxo recomendado no README |

## Decisão adotada

Usar Python 3.11.14; recomendar `uv` com `pyproject.toml` e `uv.lock` como fluxo principal; manter `pip + venv` usando `requirements.txt` exportado do lockfile como alternativa.

## O que não fazer

- Não editar `requirements.txt` manualmente; regenerá-lo a partir de `uv.lock`.
- Não tornar `uv` obrigatório nem remover a alternativa `pip + venv` sem uma nova decisão.
- Não atualizar versões ou ampliar o conjunto de dependências sem necessidade técnica demonstrada.

## Justificativa

O README passou a recomendar `uv` em 2026-11-21, mantendo `pip + venv` como alternativa. O commit `195d190` formalizou o fluxo baseado em `uv`, com lockfile e exportação, e o README atual mantém essa orientação. A comparação histórica entre ferramentas e os critérios que determinaram a preferência não estão documentados.

## Consequências

### Positivas

- As dependências resolvidas ficam registradas em `uv.lock`.
- `requirements.txt` continua disponível para ambientes que usem `pip`.
- O projeto declara uma versão de Python de referência.

### Negativas

- Há mais de um arquivo de dependências, e o export de `requirements.txt` precisa acompanhar as mudanças no lockfile.
- A configuração atual limita o projeto à série Python 3.11 (`requires-python = ">=3.11,<3.12"`).

## Limitações e riscos conhecidos

- A alternativa `pip` depende de regeneração correta de `requirements.txt` após alterações no lockfile.
- O lockfile fixa as versões atuais, mas não elimina a necessidade de manutenção e atualização de dependências.

## Condições que justificariam uma revisão futura

- Necessidade de suportar outra série de Python.
- Incompatibilidade ou indisponibilidade do fluxo `uv` em ambientes de entrega.
- Mudança do processo de instalação que dispense `requirements.txt` ou altere sua função de compatibilidade.

## Referências e evidências

- Baseline `dba3926db2ef4b985569c51d5c8ace6e2c571b06`: instruções originais de `venv` e `requirements.txt`.
- Commit `d03ae93` (autoria em 2026-11-21): recomendação inicial de `uv`, Python 3.11.14 e alternativa `pip`.
- Commit `195d190` (2026-11-24): inclusão de `.python-version`, `pyproject.toml`, `uv.lock` e export de `requirements.txt`.
- `README.md`, “Configuração do ambiente Python”; `pyproject.toml`; `uv.lock`; `requirements.txt`.
- **Pendente de evidências:** comparação original entre ferramentas e motivação específica para preferir `uv`; a decisão vigente e o fluxo estão formalizados nos artefatos versionados.

## ADRs relacionados

- [ADR-0004](0004-provedor-e-modelos-gemini.md) — inclui a versão do adaptador Google entre as dependências fixadas.
