"""Portas (Protocolos) da camada de aplicação."""

from __future__ import annotations

from typing import Protocol

from inquilino_certo.domain.models import IndexSnapshot, SimulationRecord


class IndexProvider(Protocol):
    def get_snapshot(self) -> IndexSnapshot: ...


class SimulationRepository(Protocol):
    def ping(self) -> bool: ...

    def get_by_idempotency_key(
        self, key: str, *, user_id: str | None = None
    ) -> SimulationRecord | None: ...

    def save(self, record: SimulationRecord) -> SimulationRecord: ...

    def list_recent(
        self, *, limit: int = 20, user_id: str | None = None
    ) -> list[SimulationRecord]: ...

    def list_page(
        self,
        *,
        limit: int = 20,
        user_id: str | None = None,
        cursor: str | None = None,
    ) -> tuple[list[SimulationRecord], str | None]: ...

    def delete_by_user(self, user_id: str) -> None: ...

    def close(self) -> None: ...
