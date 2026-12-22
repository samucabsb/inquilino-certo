@AGENTS.md

## Regras de sessão paralela e contexto
- Use `git worktree` isolado ao trabalhar em tarefas/branches paralelas.
- Trabalhe sempre em branch + PR (zero push direto na `main`).
- Siga estritamente `SDD -> TDD (RED -> GREEN -> REFACTOR) -> Revisão Humana`.
- Antes de alterar APIs ou contratos, confira `specs/` e rode `make openapi-sync`.
- Mantenha o Tier `T3` + Condicional Multimodal (`v1.2.0`): não adicione Airflow, MLflow, Redis, Kafka, Qdrant, Pillow, WeasyPrint ou Kubernetes sem gatilho numérico e ADR aprovado.
