# Contratos de dados e operação

Estes documentos formalizam o formato lógico dos dados e o comportamento operacional aprovado para o MVP:

- [Contrato lógico de dados](dados.md)
- [Contrato operacional do RAG](operacao.md)

Os contratos descrevem o comportamento esperado; não afirmam que os scripts já o implementam. O mapeamento físico apresentado em `dados.md` corresponde ao ORM da versão fixada de `langchain-postgres`, mas o schema real do banco ainda não foi inspecionado.

As decisões arquiteturais associadas estão no [índice de ADRs](../adr/README.md).
