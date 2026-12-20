import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, compararVistoriaApi, type VistoriaResponse } from "../api/client";
import { VerdictCard } from "./VerdictCard";

interface VistoriaFormProps {
  onSuccess: () => void;
}

interface PairDraft {
  id: string;
  ambiente: string;
  observacao: string;
  entrada: File | null;
  saida: File | null;
  entradaPreview: string | null;
  saidaPreview: string | null;
}

const MAX_PAIRS = 5;

function emptyPair(): PairDraft {
  return {
    id: crypto.randomUUID(),
    ambiente: "Sala",
    observacao: "",
    entrada: null,
    saida: null,
    entradaPreview: null,
    saidaPreview: null,
  };
}

export function VistoriaForm({ onSuccess }: VistoriaFormProps) {
  const [pairs, setPairs] = useState<PairDraft[]>([emptyPair()]);
  const [status, setStatus] = useState<"idle" | "loading" | "error" | "success">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [result, setResult] = useState<VistoriaResponse | null>(null);
  const urlsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const urls = urlsRef.current;
    return () => {
      for (const u of urls) URL.revokeObjectURL(u);
      urls.clear();
    };
  }, []);

  function updateFile(pairId: string, side: "entrada" | "saida", file: File | null) {
    setPairs((prev) =>
      prev.map((p) => {
        if (p.id !== pairId) return p;
        const oldUrl = side === "entrada" ? p.entradaPreview : p.saidaPreview;
        if (oldUrl) {
          URL.revokeObjectURL(oldUrl);
          urlsRef.current.delete(oldUrl);
        }
        const nextUrl = file ? URL.createObjectURL(file) : null;
        if (nextUrl) urlsRef.current.add(nextUrl);
        return side === "entrada"
          ? { ...p, entrada: file, entradaPreview: nextUrl }
          : { ...p, saida: file, saidaPreview: nextUrl };
      }),
    );
  }

  function updateField(pairId: string, field: "ambiente" | "observacao", value: string) {
    setPairs((prev) => prev.map((p) => (p.id === pairId ? { ...p, [field]: value } : p)));
  }

  function addPair() {
    if (pairs.length >= MAX_PAIRS) return;
    setPairs((prev) => [...prev, { ...emptyPair(), ambiente: `Ambiente ${prev.length + 1}` }]);
  }

  function removePair(pairId: string) {
    if (pairs.length <= 1) return;
    setPairs((prev) => prev.filter((p) => p.id !== pairId));
  }

  async function executar() {
    const incomplete = pairs.some((p) => !p.entrada || !p.saida);
    if (incomplete) {
      setStatus("error");
      setErrorMsg("Selecione as fotos de entrada e saída em todos os ambientes.");
      return;
    }

    const form = new FormData();
    for (const p of pairs) {
      form.append("ambiente", p.ambiente.trim() || "Ambiente");
      form.append("observacao", p.observacao.trim());
      if (p.entrada) form.append("entrada", p.entrada);
      if (p.saida) form.append("saida", p.saida);
    }

    setStatus("loading");
    setErrorMsg(null);
    setCopied(false);
    try {
      const resp = await compararVistoriaApi(form);
      setResult(resp);
      setStatus("success");
      onSuccess();
    } catch (err) {
      setStatus("error");
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Não foi possível processar a vistoria. Suas notas foram mantidas.",
      );
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void executar();
  }

  async function copyMarkdown() {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.relatorio_markdown);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  function downloadJson() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vistoria-${result.simulacao_id.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="panel">
      <div>
        <h2 className="panel-title">Vistoria inteligente (entrada × saída)</h2>
        <p className="panel-desc">
          Envie até 5 pares de fotos (JPEG, PNG ou WebP, máx. 4 MB cada). Metadados EXIF/GPS são
          removidos em memória e nenhuma foto é gravada em disco ou banco.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="vistoria-pairs no-print" noValidate>
        {pairs.map((p, idx) => (
          <fieldset key={p.id} className="pair-card">
            <legend className="pair-legend">Par {idx + 1}</legend>
            <div className="form-grid">
              <div className="field">
                <label htmlFor={`vis-amb-${p.id}`}>Ambiente</label>
                <input
                  id={`vis-amb-${p.id}`}
                  value={p.ambiente}
                  onChange={(e) => updateField(p.id, "ambiente", e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor={`vis-obs-${p.id}`}>Observação (opcional)</label>
                <input
                  id={`vis-obs-${p.id}`}
                  placeholder="Ex.: risco próximo ao rodapé"
                  value={p.observacao}
                  onChange={(e) => updateField(p.id, "observacao", e.target.value)}
                />
              </div>

              <div className="field">
                <label htmlFor={`vis-in-${p.id}`}>Foto de entrada</label>
                <input
                  id={`vis-in-${p.id}`}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => updateFile(p.id, "entrada", e.target.files?.[0] ?? null)}
                />
                {p.entradaPreview && (
                  <img
                    src={p.entradaPreview}
                    alt={`Prévia de entrada — ${p.ambiente}`}
                    className="pair-preview"
                  />
                )}
              </div>

              <div className="field">
                <label htmlFor={`vis-out-${p.id}`}>Foto de saída</label>
                <input
                  id={`vis-out-${p.id}`}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => updateFile(p.id, "saida", e.target.files?.[0] ?? null)}
                />
                {p.saidaPreview && (
                  <img
                    src={p.saidaPreview}
                    alt={`Prévia de saída — ${p.ambiente}`}
                    className="pair-preview"
                  />
                )}
              </div>
            </div>
            {pairs.length > 1 && (
              <div className="actions-row">
                <button type="button" className="btn-secondary" onClick={() => removePair(p.id)}>
                  Remover par
                </button>
              </div>
            )}
          </fieldset>
        ))}

        <div className="actions-row">
          <button type="submit" className="btn-primary" disabled={status === "loading"}>
            {status === "loading" ? "Sanitizando e comparando..." : "Comparar vistoria"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={pairs.length >= MAX_PAIRS || status === "loading"}
            onClick={addPair}
          >
            Adicionar ambiente ({pairs.length}/{MAX_PAIRS})
          </button>
        </div>
      </form>

      {status === "idle" && (
        <div className="state-box no-print" role="status">
          <strong>Pronto para comparar.</strong>
          <span>
            Adicione as fotos de entrada e saída para gerar um relatório objetivo com hashes
            SHA-256 e referência ao art. 23, III, da Lei nº 8.245/1991.
          </span>
        </div>
      )}

      {status === "error" && errorMsg && (
        <div className="state-box state-error no-print" role="alert">
          <strong>Não foi possível concluir a vistoria.</strong>
          <span>{errorMsg}</span>
          <button type="button" className="btn-secondary" onClick={() => void executar()}>
            Tentar novamente
          </button>
        </div>
      )}

      {status === "success" && result && (
        <div className="print-report">
          <VerdictCard
            veredito={result.veredito}
            headlineLabel="Ambientes analisados"
            headlineValue={`${result.itens.length} par(es)`}
            metrics={[
              { label: "Base legal", value: result.referencia_legal },
              { label: "Provedor", value: result.provider_usado },
              {
                label: "EXIF/GPS removidos",
                value: `${result.itens.reduce((acc, i) => acc + i.metadata_bytes_removed, 0)} B`,
              },
            ]}
            observacoes={result.observacoes}
          >
            <div className="memory-table-wrap">
              <table className="memory-table">
                <thead>
                  <tr>
                    <th>Ambiente</th>
                    <th>Classificação</th>
                    <th>Veredito</th>
                    <th>Detalhes</th>
                    <th>SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {result.itens.map((item) => (
                    <tr key={`${item.ambiente}-${item.entrada_sha256}`}>
                      <td>{item.ambiente}</td>
                      <td>{item.classificacao}</td>
                      <td>
                        <strong>{item.veredito}</strong>
                      </td>
                      <td>{item.descricao}</td>
                      <td className="mono">
                        {item.entrada_sha256.slice(0, 8)} / {item.saida_sha256.slice(0, 8)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </VerdictCard>

          <div className="actions-row no-print">
            <button type="button" className="btn-primary" onClick={() => void copyMarkdown()}>
              {copied ? "Markdown copiado!" : "Copiar relatório (Markdown)"}
            </button>
            <button type="button" className="btn-secondary" onClick={downloadJson}>
              Baixar JSON
            </button>
            <button type="button" className="btn-secondary" onClick={() => window.print()}>
              Imprimir / Salvar PDF
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
