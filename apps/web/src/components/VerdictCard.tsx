import type { Verdict } from "../api/client";

interface MetricItem {
  label: string;
  value: string;
}

type VerdictVariant = "confere" | "diverge" | "insuf" | "info";

interface VerdictCardProps {
  veredito: Verdict;
  headlineLabel: string;
  headlineValue: string;
  metrics: MetricItem[];
  observacoes: string[];
  snapshotInfo?: string;
  badgeText?: string;
  variantOverride?: VerdictVariant;
  children?: React.ReactNode;
}

function verdictClass(veredito: Verdict, variantOverride?: VerdictVariant): string {
  if (variantOverride === "info") return "verdict-card verdict-info";
  if (variantOverride === "confere") return "verdict-card verdict-confere";
  if (variantOverride === "diverge") return "verdict-card verdict-diverge";
  if (variantOverride === "insuf") return "verdict-card verdict-insuf";
  if (veredito === "Confere") return "verdict-card verdict-confere";
  if (veredito === "Diverge") return "verdict-card verdict-diverge";
  return "verdict-card verdict-insuf";
}

export function VerdictCard({
  veredito,
  headlineLabel,
  headlineValue,
  metrics,
  observacoes,
  snapshotInfo,
  badgeText,
  variantOverride,
  children,
}: VerdictCardProps) {
  const badgeLabel = badgeText ?? veredito;
  return (
    <section
      className={verdictClass(veredito, variantOverride)}
      aria-live="polite"
      aria-label={`Resultado: ${badgeLabel}`}
    >
      <div className="verdict-header">
        <span className="verdict-badge">{badgeLabel}</span>
        <div>
          <span className="metric-label">{headlineLabel}: </span>
          <span className="verdict-value">{headlineValue}</span>
        </div>
      </div>

      <div className="metrics-grid">
        {metrics.map((m) => (
          <div key={m.label} className="metric-item">
            <div className="metric-label">{m.label}</div>
            <div className="metric-val">{m.value}</div>
          </div>
        ))}
      </div>

      {observacoes.length > 0 && (
        <ul className="notes-list">
          {observacoes.map((obs) => (
            <li key={obs}>{obs}</li>
          ))}
        </ul>
      )}

      {children}

      {snapshotInfo && <p className="mono">{snapshotInfo}</p>}
    </section>
  );
}
