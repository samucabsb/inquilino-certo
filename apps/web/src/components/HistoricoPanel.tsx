import { useCallback, useEffect, useState } from "react";
import { ApiError, fetchSimulacoes, type SimulationListResponse } from "../api/client";
import { formatDateTimeBr } from "../utils/format";

interface HistoricoPanelProps {
  isActive: boolean;
  refreshKey: number;
  isAuthenticated?: boolean;
  onStartCalculation: () => void;
}

const KIND_LABELS: Record<string, string> = {
  reajuste: "Reajuste",
  multa_rescisao: "Multa de rescisão",
  atraso: "Atraso",
  auditoria_contrato: "Auditoria de contrato",
  vistoria: "Vistoria",
};

function verdictPillClass(veredito: string): string {
  if (veredito === "Confere") return "tier-pill status-pill-confere";
  if (veredito === "Diverge") return "tier-pill status-pill-diverge";
  return "tier-pill status-pill-insuf";
}

function formatSummary(raw: string): string {
  return raw.replace(/->/g, "→").replace(/R\$\s+/g, "R$\u00a0");
}

export function HistoricoPanel({
  isActive,
  refreshKey,
  isAuthenticated = false,
  onStartCalculation,
}: HistoricoPanelProps) {
  const [status, setStatus] = useState<"loading" | "error" | "success">("loading");
  const [loadingMore, setLoadingMore] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [data, setData] = useState<SimulationListResponse["items"]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    setStatus("loading");
    setErrorMsg(null);
    try {
      const resp = await fetchSimulacoes(5);
      setData(resp.items);
      setNextCursor(resp.next_cursor ?? null);
      setStatus("success");
    } catch (err) {
      setStatus("error");
      setErrorMsg(
        err instanceof ApiError ? err.message : "Erro ao carregar histórico de simulações.",
      );
    }
  }, []);

  const carregarMais = useCallback(async () => {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    setErrorMsg(null);
    try {
      const resp = await fetchSimulacoes(5, nextCursor);
      setData((prev) => {
        const seen = new Set(prev.map((item) => item.id));
        return [...prev, ...resp.items.filter((item) => !seen.has(item.id))];
      });
      setNextCursor(resp.next_cursor ?? null);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Erro ao carregar mais simulações.");
    } finally {
      setLoadingMore(false);
    }
  }, [loadingMore, nextCursor]);

  useEffect(() => {
    if (!isActive) return;
    void carregar();
  }, [carregar, isActive, refreshKey]);

  return (
    <div className="panel">
      <div>
        <h2 className="panel-title">Histórico recente</h2>
        <p className="panel-desc">
          {isAuthenticated
            ? "Simulações salvas na sua conta autenticada."
            : "Simulações anônimas desta sessão. Entre em uma conta para manter seu histórico isolado."}
        </p>
      </div>

      {status === "loading" && (
        <div className="state-box" role="status">
          <strong>Carregando simulações...</strong>
          <span>Buscando registros recentes.</span>
        </div>
      )}

      {status === "error" && errorMsg && (
        <div className="state-box state-error" role="alert">
          <strong>Não foi possível carregar o histórico.</strong>
          <span>{errorMsg}</span>
          <button type="button" className="btn-secondary" onClick={() => void carregar()}>
            Tentar novamente
          </button>
        </div>
      )}

      {status === "success" && data.length === 0 && (
        <div className="state-box" role="status">
          <strong>Nenhuma simulação salva ainda.</strong>
          <span>Faça sua primeira conferência de reajuste, multa ou atraso.</span>
          <button type="button" className="btn-primary" onClick={onStartCalculation}>
            Simular reajuste agora
          </button>
        </div>
      )}

      {status === "success" && data.length > 0 && (
        <>
          <ul className="history-list">
            {data.map((item) => (
              <li key={item.id} className="history-item">
                <div>
                  <strong>{KIND_LABELS[item.kind] ?? item.kind}</strong>
                  <div>{formatSummary(item.summary)}</div>
                  <div className="field-hint">{formatDateTimeBr(item.created_at_utc)}</div>
                </div>
                <span className={verdictPillClass(item.veredito)}>{item.veredito}</span>
              </li>
            ))}
          </ul>
          {nextCursor && (
            <div className="actions-row">
              <button
                type="button"
                className="btn-secondary"
                disabled={loadingMore}
                onClick={() => void carregarMais()}
              >
                {loadingMore ? "Carregando..." : "Carregar mais"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
