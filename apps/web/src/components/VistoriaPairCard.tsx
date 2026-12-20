export interface PairDraft {
  id: string;
  ambiente: string;
  observacao: string;
  entrada: File | null;
  saida: File | null;
  entradaPreview: string | null;
  saidaPreview: string | null;
}

interface VistoriaPairCardProps {
  index: number;
  pair: PairDraft;
  canRemove: boolean;
  onUpdateField: (pairId: string, field: "ambiente" | "observacao", value: string) => void;
  onUpdateFile: (pairId: string, side: "entrada" | "saida", file: File | null) => void;
  onRemove: (pairId: string) => void;
}

export function VistoriaPairCard({
  index,
  pair,
  canRemove,
  onUpdateField,
  onUpdateFile,
  onRemove,
}: VistoriaPairCardProps) {
  return (
    <fieldset className="pair-card">
      <legend className="pair-legend">Par {index + 1}</legend>
      <div className="form-grid">
        <div className="field">
          <label htmlFor={`vis-amb-${pair.id}`}>Ambiente</label>
          <input
            id={`vis-amb-${pair.id}`}
            value={pair.ambiente}
            onChange={(e) => onUpdateField(pair.id, "ambiente", e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`vis-obs-${pair.id}`}>Observação (opcional)</label>
          <input
            id={`vis-obs-${pair.id}`}
            placeholder="Ex.: risco próximo ao rodapé"
            value={pair.observacao}
            onChange={(e) => onUpdateField(pair.id, "observacao", e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor={`vis-in-${pair.id}`}>Foto de entrada</label>
          <input
            id={`vis-in-${pair.id}`}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => onUpdateFile(pair.id, "entrada", e.target.files?.[0] ?? null)}
          />
          {pair.entradaPreview && (
            <img
              src={pair.entradaPreview}
              alt={`Prévia de entrada — ${pair.ambiente}`}
              className="pair-preview"
            />
          )}
        </div>

        <div className="field">
          <label htmlFor={`vis-out-${pair.id}`}>Foto de saída</label>
          <input
            id={`vis-out-${pair.id}`}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => onUpdateFile(pair.id, "saida", e.target.files?.[0] ?? null)}
          />
          {pair.saidaPreview && (
            <img
              src={pair.saidaPreview}
              alt={`Prévia de saída — ${pair.ambiente}`}
              className="pair-preview"
            />
          )}
        </div>
      </div>
      {canRemove && (
        <div className="actions-row">
          <button type="button" className="btn-secondary" onClick={() => onRemove(pair.id)}>
            Remover par
          </button>
        </div>
      )}
    </fieldset>
  );
}
