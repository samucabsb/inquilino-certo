@AGENTS.md

## Regras de sessão paralela e contexto
- Use `git worktree` isolado ao trabalhar em tarefas/branches paralelas.
- Siga estritamente `SDD -> TDD (RED -> GREEN -> REFACTOR) -> Revisão Humana`.
- Antes de alterar APIs ou contratos, confira `specs/spec.md` e rode `make openapi-sync`.
- Não adicione Airflow, MLflow, Redis, Kafka, Kubernetes ou dependências de LLM na Fase 1 (`T2`).
