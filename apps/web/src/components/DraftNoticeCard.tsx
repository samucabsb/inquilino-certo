import { useEffect, useState } from "react";

interface DraftNoticeCardProps {
  initialDraft: string;
}

export function DraftNoticeCard({ initialDraft }: DraftNoticeCardProps) {
  const [draft, setDraft] = useState(initialDraft);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setDraft(initialDraft);
    setCopied(false);
  }, [initialDraft]);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(draft);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <section className="draft-notice-card" aria-label="Minuta neutra revisável">
      <div className="draft-notice-header">
        <strong>Minuta neutra de esclarecimento / contraproposta (revisável)</strong>
        <button type="button" className="btn-secondary" onClick={() => void handleCopy()}>
          {copied ? "Minuta copiada!" : "Copiar minuta"}
        </button>
      </div>
      <label className="sr-only" htmlFor="minuta-notificacao-texto">
        Texto editável da minuta neutra
      </label>
      <textarea
        id="minuta-notificacao-texto"
        className="draft-notice-textarea"
        rows={9}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
      />
      <span className="field-hint">
        Rascunho informativo gerado automaticamente para revisão humana (HITL). Adapte nomes e
        datas antes de enviar; não substitui advogado.
      </span>
    </section>
  );
}
