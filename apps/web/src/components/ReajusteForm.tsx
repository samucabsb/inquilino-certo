import { useState, type FormEvent } from "react";
import { ApiError, calcularReajusteApi, type ReajusteResponse } from "../api/client";
import { formatCents, formatDecimalBr, parseBrlToCents } from "../utils/format";
import { VerdictCard } from "./VerdictCard";

interface ReajusteFormProps {
  onSuccess: () => void;
}

export function ReajusteForm({ onSuccess }: ReajusteFormProps) {
  const [aluguel, setAluguel] = useState("2500,00");
  const [indice, setIndice] = useState<"IPCA" | "IGP-M">("IPCA");
  const [inicio, setInicio] = useState("2025-01");
  const [fim, setFim] = useState("2025-12");
  const [cobrado, setCobrado] = useState("");
  const [aplicarDeflacao, setAplicarDeflacao] = useState(false);

  const [status, setStatus] = useState<"idle" | "loading" | "error" | "success">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [errorSource, setErrorSource] = useState<"validation" | "api" | null>(null);
  const [invalidField, setInvalidField] = useState<"aluguel" | "cobrado" | null>(null);
  const [result, setResult] = useState<ReajusteResponse | null>(null);

  async function executar() {
    const aluguelCents = parseBrlToCents(aluguel);
    if (aluguelCents === null || aluguelCents <= 0) {
      setStatus("error");
      setErrorSource("validation");
      setInvalidField("aluguel");
      setErrorMsg("Informe um aluguel atual válido em reais (maior que R$ 0,00).");
      return;
    }

    const cobradoCents = cobrado.trim() ? parseBrlToCents(cobrado) : null;
    if (cobrado.trim() && cobradoCents === null) {
      setStatus("error");
      setErrorSource("validation");
      setInvalidField("cobrado");
      setErrorMsg("Valor cobrado inválido. Use formato como 2650,00.");
      return;
    }

    setStatus("loading");
    setErrorMsg(null);
    setErrorSource(null);
    setInvalidField(null);
    try {
      const response = await calcularReajusteApi(
        {
          aluguel_atual_cents: aluguelCents,
          indice,
          competencia_inicio: inicio,
          competencia_fim: fim,
          valor_cobrado_cents: cobradoCents,
          aplicar_deflacao: aplicarDeflacao,
        },
        crypto.randomUUID(),
      );
      setResult(response);
      setStatus("success");
      onSuccess();
    } catch (err) {
      setStatus("error");
      setErrorSource("api");
      setErrorMsg(
        err instanceof ApiError ? err.message : "Erro inesperado ao calcular reajuste.",
      );
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void executar();
  }

  const isInformativeOnly =
    result !== null && result.valor_cobrado_cents === null && result.veredito === "Confere";

  return (
    <div className="panel">
      <div>
        <h2 className="panel-title">Reajuste anual de aluguel</h2>
        <p className="panel-desc">
          Calcula o reajuste acumulado usando índices oficiais (IPCA ou IGP-M) e mostra a memória
          mês a mês.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="form-grid" noValidate>
        <div className="field">
          <label htmlFor="reajuste-aluguel">Aluguel atual (R$)</label>
          <input
            id="reajuste-aluguel"
            inputMode="decimal"
            value={aluguel}
            aria-invalid={invalidField === "aluguel"}
            className={invalidField === "aluguel" ? "input-invalid" : undefined}
            onChange={(e) => {
              setAluguel(e.target.value);
              if (invalidField === "aluguel") setInvalidField(null);
            }}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="reajuste-indice">Índice contratual</label>
          <select
            id="reajuste-indice"
            value={indice}
            onChange={(e) => setIndice(e.target.value as "IPCA" | "IGP-M")}
          >
            <option value="IPCA">IPCA (IBGE)</option>
            <option value="IGP-M">IGP-M (FGV)</option>
          </select>
        </div>

        <div className="field">
          <label htmlFor="reajuste-inicio">Mês inicial (AAAA-MM)</label>
          <input
            id="reajuste-inicio"
            type="month"
            value={inicio}
            onChange={(e) => setInicio(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="reajuste-fim">Mês final (AAAA-MM)</label>
          <input
            id="reajuste-fim"
            type="month"
            value={fim}
            onChange={(e) => setFim(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="reajuste-cobrado">Valor cobrado no boleto (opcional, R$)</label>
          <input
            id="reajuste-cobrado"
            inputMode="decimal"
            placeholder="Ex.: 2650,00"
            value={cobrado}
            aria-invalid={invalidField === "cobrado"}
            className={invalidField === "cobrado" ? "input-invalid" : undefined}
            onChange={(e) => {
              setCobrado(e.target.value);
              if (invalidField === "cobrado") setInvalidField(null);
            }}
          />
          <span className="field-hint">
            Se informado, o sistema compara e retorna Confere ou Diverge.
          </span>
        </div>

        <div className="field" style={{ justifyContent: "center", paddingTop: "18px" }}>
          <label className="checkbox-row" htmlFor="reajuste-deflacao">
            <input
              id="reajuste-deflacao"
              type="checkbox"
              checked={aplicarDeflacao}
              onChange={(e) => setAplicarDeflacao(e.target.checked)}
            />
            Aplicar redução se a variação acumulada do período for negativa (deflação)
          </label>
        </div>

        <div className="field-full actions-row">
          <button type="submit" className="btn-primary" disabled={status === "loading"}>
            {status === "loading" ? "Calculando..." : "Conferir reajuste"}
          </button>
          {(result !== null || status === "error") && (
            <button
              type="button"
              className="btn-secondary"
              disabled={status === "loading"}
              onClick={() => {
                setResult(null);
                setErrorMsg(null);
                setErrorSource(null);
                setInvalidField(null);
                setStatus("idle");
              }}
            >
              Limpar resultado
            </button>
          )}
        </div>
      </form>

      {status === "idle" && (
        <div className="state-box" role="status">
          <strong>Pronto para conferir.</strong>
          <span>Preencha os campos acima e clique em “Conferir reajuste”.</span>
        </div>
      )}

      {status === "error" && errorMsg && (
        <div className="state-box state-error" role="alert">
          <strong>Não foi possível calcular.</strong>
          <span>{errorMsg}</span>
          {errorSource === "api" && (
            <button type="button" className="btn-secondary" onClick={() => void executar()}>
              Tentar novamente
            </button>
          )}
        </div>
      )}

      {status === "success" && result && (
        <VerdictCard
          veredito={result.veredito}
          {...(isInformativeOnly
            ? { badgeText: "Cálculo informativo", variantOverride: "info" as const }
            : {})}
          headlineLabel={
            result.novo_aluguel_cents !== null ? "Novo aluguel calculado" : "Situação"
          }
          headlineValue={
            result.novo_aluguel_cents !== null
              ? formatCents(result.novo_aluguel_cents)
              : "Dados insuficientes"
          }
          metrics={[
            { label: "Aluguel atual", value: formatCents(result.aluguel_atual_cents) },
            {
              label: "Variação acumulada",
              value:
                result.variacao_acumulada_percentual !== null
                  ? `${formatDecimalBr(result.variacao_acumulada_percentual)}%`
                  : "—",
            },
            {
              label: "Diferença vs. cobrado",
              value: result.diferenca_cents !== null ? formatCents(result.diferenca_cents) : "—",
            },
          ]}
          observacoes={result.observacoes}
          snapshotInfo={`Referência de índices: BCB ${result.snapshot_version}`}
        >
          {result.memoria_mensal.length > 0 && (
            <div className="memory-table-wrap">
              <table className="memory-table">
                <thead>
                  <tr>
                    <th>Competência</th>
                    <th>Variação mensal</th>
                    <th>Fator acumulado</th>
                  </tr>
                </thead>
                <tbody>
                  {result.memoria_mensal.map((linha) => (
                    <tr key={linha.competencia}>
                      <td>{linha.competencia}</td>
                      <td>{formatDecimalBr(linha.variacao_percentual)}%</td>
                      <td>{formatDecimalBr(linha.fator_acumulado)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </VerdictCard>
      )}
    </div>
  );
}
