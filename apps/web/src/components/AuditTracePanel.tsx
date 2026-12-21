import type { components } from "../api/schema";

type AgentStep = components["schemas"]["AgentStepDTO"];
type TriagemRisco = components["schemas"]["TriagemRiscoDTO"];

interface AuditTracePanelProps {
  steps?: AgentStep[] | undefined;
  triagem?: TriagemRisco | null | undefined;
  citacoesBloqueadas?: number | undefined;
}

export function AuditTracePanel({
  steps = [],
  triagem = null,
  citacoesBloqueadas = 0,
}: AuditTracePanelProps) {
  if (steps.length === 0 && !triagem) return null;

  return (
    <details className="trace-panel">
      <summary className="trace-summary">
        Trilha de execução multiagente ({steps.length} etapa{steps.length === 1 ? "" : "s"})
        {triagem ? ` • tema: ${triagem.tema}` : ""}
        {citacoesBloqueadas > 0 ? ` • ${citacoesBloqueadas} citação(ões) filtrada(s)` : ""}
      </summary>
      <div className="trace-body">
        {triagem && (
          <p className="field-hint">
            Triagem rápida: <strong>{triagem.tema}</strong> (confiança{" "}
            {Math.round(triagem.confianca * 100)}%, origem: <code>{triagem.origem}</code>).
          </p>
        )}
        <div className="memory-table-wrap">
          <table className="memory-table">
            <thead>
              <tr>
                <th>Agente</th>
                <th>Status</th>
                <th>Duração</th>
                <th>Tokens</th>
                <th>Resumo técnico (sem PII)</th>
              </tr>
            </thead>
            <tbody>
              {steps.map((s) => (
                <tr key={s.agente}>
                  <td>
                    <code>{s.agente}</code>
                  </td>
                  <td>{s.status}</td>
                  <td>{s.duration_ms.toFixed(1)} ms</td>
                  <td>
                    {s.tokens_in}/{s.tokens_out}
                  </td>
                  <td>{s.nota}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  );
}
