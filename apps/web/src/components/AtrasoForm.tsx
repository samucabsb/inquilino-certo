import { useState, type FormEvent } from "react";
import { ApiError, calcularAtrasoApi, type AtrasoResponse } from "../api/client";
import { formatCents, parseBrlToCents } from "../utils/format";
import { VerdictCard } from "./VerdictCard";

interface AtrasoFormProps {
  onSuccess: () => void;
}

export function AtrasoForm({ onSuccess }: AtrasoFormProps) {
  const [valorOriginal, setValorOriginal] = useState("2000,00");
  const [vencimento, setVencimento] = useState("2026-05-10");
  const [pagamento, setPagamento] = useState("2026-05-25");
  const [multaPct, setMultaPct] = useState("10");
  const [jurosPct, setJurosPct] = useState("1");
  const [indice, setIndice] = useState<"" | "IPCA" | "IGP-M">("");
  const [cobrado, setCobrado] = useState("");

  const [status, setStatus] = useState<"idle" | "loading" | "error" | "success">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<AtrasoResponse | null>(null);

  async function executar() {
    const origCents = parseBrlToCents(valorOriginal);
    if (origCents === null || origCents <= 0) {
      setStatus("error");
      setErrorMsg("Informe um valor original válido em reais.");
      return;
    }
    const cobradoCents = cobrado.trim() ? parseBrlToCents(cobrado) : null;
    if (cobrado.trim() && cobradoCents === null) {
      setStatus("error");
      setErrorMsg("Valor cobrado inválido.");
      return;
    }

    setStatus("loading");
    setErrorMsg(null);
    try {
      const response = await calcularAtrasoApi(
        {
          valor_original_cents: origCents,
          data_vencimento: vencimento,
          data_pagamento: pagamento,
          multa_moratoria_percentual: multaPct.replace(",", "."),
          juros_mensal_percentual: jurosPct.replace(",", "."),
          valor_cobrado_cents: cobradoCents,
          indice_correcao: indice || null,
        },
        crypto.randomUUID(),
      );
      setResult(response);
      setStatus("success");
      onSuccess();
    } catch (err) {
      setStatus("error");
      setErrorMsg(
        err instanceof ApiError ? err.message : "Erro inesperado ao calcular atraso.",
      );
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void executar();
  }

  return (
    <div className="panel">
      <div>
        <h2 className="panel-title">Juros, multa e correção de atraso</h2>
        <p className="panel-desc">
          Multa moratória configurável, juros simples pro-rata die e correção opcional pelo
          snapshot de índices.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="form-grid" noValidate>
        <div className="field">
          <label htmlFor="atraso-valor">Valor original em atraso (R$)</label>
          <input
            id="atraso-valor"
            inputMode="decimal"
            value={valorOriginal}
            onChange={(e) => setValorOriginal(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="atraso-cobrado">Valor cobrado no boleto (opcional, R$)</label>
          <input
            id="atraso-cobrado"
            inputMode="decimal"
            placeholder="Ex.: 2210,00"
            value={cobrado}
            onChange={(e) => setCobrado(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="atraso-vencimento">Data de vencimento</label>
          <input
            id="atraso-vencimento"
            type="date"
            value={vencimento}
            onChange={(e) => setVencimento(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="atraso-pagamento">Data de pagamento</label>
          <input
            id="atraso-pagamento"
            type="date"
            value={pagamento}
            onChange={(e) => setPagamento(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="atraso-multa">Multa moratória (%)</label>
          <input
            id="atraso-multa"
            inputMode="decimal"
            value={multaPct}
            onChange={(e) => setMultaPct(e.target.value)}
            required
          />
          <div className="actions-row" style={{ marginTop: "4px" }}>
            <button
              type="button"
              className="btn-secondary"
              style={{ minHeight: "36px", padding: "2px 10px", fontSize: "0.8rem" }}
              onClick={() => setMultaPct("2")}
            >
              Usar 2%
            </button>
            <button
              type="button"
              className="btn-secondary"
              style={{ minHeight: "36px", padding: "2px 10px", fontSize: "0.8rem" }}
              onClick={() => setMultaPct("10")}
            >
              Usar 10%
            </button>
          </div>
        </div>

        <div className="field">
          <label htmlFor="atraso-juros">Juros simples (% ao mês)</label>
          <input
            id="atraso-juros"
            inputMode="decimal"
            value={jurosPct}
            onChange={(e) => setJurosPct(e.target.value)}
            required
          />
        </div>

        <div className="field field-full">
          <label htmlFor="atraso-indice">Correção monetária (opcional)</label>
          <select
            id="atraso-indice"
            value={indice}
            onChange={(e) => setIndice(e.target.value as "" | "IPCA" | "IGP-M")}
          >
            <option value="">Sem correção monetária</option>
            <option value="IPCA">Corrigir pelo IPCA (meses completos)</option>
            <option value="IGP-M">Corrigir pelo IGP-M (meses completos)</option>
          </select>
        </div>

        <div className="field-full actions-row">
          <button type="submit" className="btn-primary" disabled={status === "loading"}>
            {status === "loading" ? "Calculando..." : "Conferir atraso"}
          </button>
        </div>
      </form>

      {status === "idle" && (
        <div className="state-box" role="status">
          <strong>Pronto para conferir.</strong>
          <span>Preencha o boleto original e as datas para ver multa, juros e total.</span>
        </div>
      )}

      {status === "error" && errorMsg && (
        <div className="state-box state-error" role="alert">
          <strong>Não foi possível calcular.</strong>
          <span>{errorMsg}</span>
          <button type="button" className="btn-secondary" onClick={() => void executar()}>
            Tentar novamente
          </button>
        </div>
      )}

      {status === "success" && result && (
        <VerdictCard
          veredito={result.veredito}
          headlineLabel="Total devido calculado"
          headlineValue={
            result.total_devido_cents !== null
              ? formatCents(result.total_devido_cents)
              : "Dados insuficientes"
          }
          metrics={[
            { label: "Dias em atraso", value: `${result.dias_atraso}` },
            { label: "Multa moratória", value: formatCents(result.multa_moratoria_cents) },
            { label: "Juros simples", value: formatCents(result.juros_cents) },
            {
              label: "Correção monetária",
              value:
                result.correcao_cents !== null ? formatCents(result.correcao_cents) : "—",
            },
          ]}
          observacoes={result.observacoes}
        />
      )}
    </div>
  );
}
