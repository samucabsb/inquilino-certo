import { useState, type FormEvent } from "react";
import {
  ApiError,
  auditarContratoApi,
  extrairContratoApi,
  type AuditContractResponse,
  type ExtractContractResponse,
} from "../api/client";
import { formatCents, parseBrlToCents } from "../utils/format";
import { VerdictCard } from "./VerdictCard";

interface ContratoAuditFormProps {
  onSuccess: () => void;
}

export function ContratoAuditForm({ onSuccess }: ContratoAuditFormProps) {
  const [texto, setTexto] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [stage, setStage] = useState<"input" | "confirm" | "done">("input");
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [extracted, setExtracted] = useState<ExtractContractResponse | null>(null);
  const [aluguel, setAluguel] = useState("");
  const [indice, setIndice] = useState<"" | "IPCA" | "IGP-M">("");
  const [multaBase, setMultaBase] = useState("");
  const [prazoMeses, setPrazoMeses] = useState("");
  const [clausulasTexto, setClausulasTexto] = useState("");
  const [confirmado, setConfirmado] = useState(false);

  const [result, setResult] = useState<AuditContractResponse | null>(null);

  async function handleExtract(e: FormEvent) {
    e.preventDefault();
    if (!file && !texto.trim()) {
      setStatus("error");
      setErrorMsg("Envie um PDF nativo ou cole o texto do contrato para continuar.");
      return;
    }

    setStatus("loading");
    setErrorMsg(null);
    try {
      const ext = await extrairContratoApi({ texto, arquivo: file });
      setExtracted(ext);
      setAluguel(ext.aluguel_cents !== null ? (ext.aluguel_cents / 100).toFixed(2).replace(".", ",") : "");
      setIndice(ext.indice ?? "");
      setMultaBase(ext.multa_base_alugueis ?? "");
      setPrazoMeses(ext.prazo_meses !== null ? String(ext.prazo_meses) : "");
      setClausulasTexto(ext.texto_redigido);
      setConfirmado(false);
      setStage("confirm");
      setStatus("idle");
    } catch (err) {
      setStatus("error");
      setErrorMsg(err instanceof ApiError ? err.message : "Erro ao extrair dados do contrato.");
    }
  }

  async function handleAudit(e: FormEvent) {
    e.preventDefault();
    if (!confirmado) {
      setStatus("error");
      setErrorMsg("Marque a confirmação humana dos campos lidos antes de auditar.");
      return;
    }
    const aluguelCents = aluguel.trim() ? parseBrlToCents(aluguel) : null;
    const prazoNum = prazoMeses.trim() ? Number.parseInt(prazoMeses, 10) : null;

    setStatus("loading");
    setErrorMsg(null);
    try {
      const res = await auditarContratoApi({
        confirmado_pelo_usuario: true,
        aluguel_cents: aluguelCents,
        indice: indice || null,
        multa_base_alugueis: multaBase.trim() ? multaBase.replace(",", ".") : null,
        prazo_meses: prazoNum && Number.isFinite(prazoNum) ? prazoNum : null,
        clausulas_texto: clausulasTexto,
      });
      setResult(res);
      setStage("done");
      setStatus("idle");
      onSuccess();
    } catch (err) {
      setStatus("error");
      setErrorMsg(err instanceof ApiError ? err.message : "Erro ao auditar contrato.");
    }
  }

  function reset() {
    setStage("input");
    setStatus("idle");
    setErrorMsg(null);
    setExtracted(null);
    setResult(null);
    setConfirmado(false);
  }

  return (
    <div className="panel">
      <div>
        <h2 className="panel-title">Auditar contrato (texto ou PDF nativo)</h2>
        <p className="panel-desc">
          Dados pessoais (CPF/e-mail/telefone) são mascarados em memória. Nenhum PDF bruto é salvo.
          O parecer exige sua confirmação antes de ser emitido.
        </p>
      </div>

      {stage === "input" && (
        <form onSubmit={(e) => void handleExtract(e)} className="form-grid" noValidate>
          <div className="field field-full">
            <label htmlFor="contrato-pdf">PDF nativo do contrato (opcional, máx. 5 MB)</label>
            <input
              id="contrato-pdf"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </div>

          <div className="field field-full">
            <label htmlFor="contrato-texto">Ou cole o texto/cláusulas do contrato</label>
            <textarea
              id="contrato-texto"
              rows={5}
              placeholder="Ex.: Aluguel mensal de R$ 2.400,00, reajuste pelo IPCA, multa de 3 aluguéis, prazo de 30 meses..."
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
            />
          </div>

          <div className="field-full actions-row">
            <button type="submit" className="btn-primary" disabled={status === "loading"}>
              {status === "loading" ? "Lendo contrato..." : "Extrair campos para revisão"}
            </button>
          </div>
        </form>
      )}

      {stage === "confirm" && extracted && (
        <form onSubmit={(e) => void handleAudit(e)} className="form-grid" noValidate>
          <div className="field-full state-box" role="status">
            <strong>Etapa de confirmação humana (HITL)</strong>
            <span>
              Revise e corrija os campos abaixo antes de gerar o parecer. PII mascarados:{" "}
              <strong>{extracted.pii_mascarados}</strong>.
            </span>
            {extracted.texto_truncado && (
              <span>
                Aviso: o contrato excedeu 20.000 caracteres e foi limitado explicitamente a esse
                teto antes da auditoria.
              </span>
            )}
            {extracted.prompt_injection_detectado && (
              <span>
                Aviso de segurança: padrão de instrução injetada foi detectado e isolado como dado.
              </span>
            )}
          </div>

          <div className="field">
            <label htmlFor="hitl-aluguel">Aluguel mensal (R$)</label>
            <input
              id="hitl-aluguel"
              inputMode="decimal"
              value={aluguel}
              onChange={(e) => setAluguel(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="hitl-indice">Índice de reajuste</label>
            <select
              id="hitl-indice"
              value={indice}
              onChange={(e) => setIndice(e.target.value as "" | "IPCA" | "IGP-M")}
            >
              <option value="">Não informado</option>
              <option value="IPCA">IPCA</option>
              <option value="IGP-M">IGP-M</option>
            </select>
          </div>

          <div className="field">
            <label htmlFor="hitl-multa">Multa base (nº de aluguéis)</label>
            <input
              id="hitl-multa"
              inputMode="decimal"
              value={multaBase}
              onChange={(e) => setMultaBase(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="hitl-prazo">Prazo total (meses)</label>
            <input
              id="hitl-prazo"
              inputMode="numeric"
              value={prazoMeses}
              onChange={(e) => setPrazoMeses(e.target.value)}
            />
          </div>

          <div className="field field-full">
            <label className="checkbox-row" htmlFor="hitl-confirm">
              <input
                id="hitl-confirm"
                type="checkbox"
                checked={confirmado}
                onChange={(e) => setConfirmado(e.target.checked)}
              />
              Confirmo que revisei os campos acima antes da auditoria
            </label>
          </div>

          <div className="field-full actions-row">
            <button type="submit" className="btn-primary" disabled={status === "loading"}>
              {status === "loading" ? "Auditando..." : "Confirmar e auditar"}
            </button>
            <button type="button" className="btn-secondary" onClick={reset}>
              Voltar
            </button>
          </div>
        </form>
      )}

      {status === "error" && errorMsg && (
        <div className="state-box state-error" role="alert">
          <strong>Atenção</strong>
          <span>{errorMsg}</span>
        </div>
      )}

      {stage === "done" && result && (
        <>
          <VerdictCard
            veredito={result.veredito}
            headlineLabel="Achados verificados"
            headlineValue={`${result.achados.length} item(ns)`}
            metrics={[
              {
                label: "Aluguel confirmado",
                value: aluguel.trim() ? formatCents(parseBrlToCents(aluguel) ?? 0) : "—",
              },
              { label: "Citações legais", value: String(result.evidencias_legais.length) },
              { label: "Provedor síntese", value: result.provider_usado },
              { label: "PII mascarados", value: String(result.pii_mascarados) },
            ]}
            observacoes={result.observacoes}
          >
            {result.resumo_ia && <p>{result.resumo_ia}</p>}
            <ul className="notes-list">
              {result.achados.map((a) => (
                <li key={a.tema}>
                  <strong>
                    [{a.veredito}] {a.tema}:
                  </strong>{" "}
                  {a.detalhe}
                  {a.citacao_sugerida ? ` (${a.citacao_sugerida})` : ""}
                </li>
              ))}
            </ul>
            {result.evidencias_legais.length > 0 && (
              <div className="citation-list">
                {result.evidencias_legais.map((ev) => (
                  <article key={ev.id} className="citation-card">
                    <strong>{ev.citacao}</strong>
                    <p>{ev.texto}</p>
                  </article>
                ))}
              </div>
            )}
          </VerdictCard>
          <div className="actions-row">
            <button type="button" className="btn-secondary" onClick={reset}>
              Auditar outro contrato
            </button>
          </div>
        </>
      )}
    </div>
  );
}
