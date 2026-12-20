import { useState, type FormEvent } from "react";
import {
  ApiError,
  calcularMultaRescisaoApi,
  type MultaRescisaoResponse,
} from "../api/client";
import { formatCents, parseBrlToCents } from "../utils/format";
import { VerdictCard } from "./VerdictCard";

interface MultaRescisaoFormProps {
  onSuccess: () => void;
}

export function MultaRescisaoForm({ onSuccess }: MultaRescisaoFormProps) {
  const [aluguel, setAluguel] = useState("3000,00");
  const [multaBase, setMultaBase] = useState("3");
  const [dataInicio, setDataInicio] = useState("2025-01-01");
  const [dataFim, setDataFim] = useState("2027-07-01");
  const [dataSaida, setDataSaida] = useState("2026-01-01");
  const [cobrado, setCobrado] = useState("");
  const [transferencia, setTransferencia] = useState(false);

  const [status, setStatus] = useState<"idle" | "loading" | "error" | "success">("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [result, setResult] = useState<MultaRescisaoResponse | null>(null);

  async function executar() {
    const aluguelCents = parseBrlToCents(aluguel);
    if (aluguelCents === null || aluguelCents <= 0) {
      setStatus("error");
      setErrorMsg("Informe um aluguel mensal válido em reais.");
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
      const response = await calcularMultaRescisaoApi(
        {
          aluguel_cents: aluguelCents,
          multa_base_alugueis: multaBase.replace(",", "."),
          data_inicio_contrato: dataInicio,
          data_fim_contrato: dataFim,
          data_saida: dataSaida,
          valor_cobrado_cents: cobradoCents,
          isencao_transferencia_emprego: transferencia,
        },
        crypto.randomUUID(),
      );
      setResult(response);
      setStatus("success");
      onSuccess();
    } catch (err) {
      setStatus("error");
      setErrorMsg(
        err instanceof ApiError ? err.message : "Erro inesperado ao calcular multa.",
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
        <h2 className="panel-title">Multa proporcional de rescisão</h2>
        <p className="panel-desc">
          Art. 4º da Lei do Inquilinato (Lei nº 8.245/1991): cálculo proporcional aos dias
          restantes do contrato.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="form-grid" noValidate>
        <div className="field">
          <label htmlFor="multa-aluguel">Aluguel mensal (R$)</label>
          <input
            id="multa-aluguel"
            inputMode="decimal"
            value={aluguel}
            onChange={(e) => setAluguel(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="multa-base">Multa cheia contratual (nº de aluguéis)</label>
          <input
            id="multa-base"
            inputMode="decimal"
            value={multaBase}
            onChange={(e) => setMultaBase(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="multa-inicio">Início do contrato</label>
          <input
            id="multa-inicio"
            type="date"
            value={dataInicio}
            onChange={(e) => setDataInicio(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="multa-fim">Fim do contrato</label>
          <input
            id="multa-fim"
            type="date"
            value={dataFim}
            onChange={(e) => setDataFim(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="multa-saida">Data prevista de saída</label>
          <input
            id="multa-saida"
            type="date"
            value={dataSaida}
            onChange={(e) => setDataSaida(e.target.value)}
            required
          />
        </div>

        <div className="field">
          <label htmlFor="multa-cobrado">Valor cobrado (opcional, R$)</label>
          <input
            id="multa-cobrado"
            inputMode="decimal"
            placeholder="Ex.: 4500,00"
            value={cobrado}
            onChange={(e) => setCobrado(e.target.value)}
          />
        </div>

        <div className="field-full">
          <label className="checkbox-row" htmlFor="multa-transferencia">
            <input
              id="multa-transferencia"
              type="checkbox"
              checked={transferencia}
              onChange={(e) => setTransferencia(e.target.checked)}
            />
            Rescisão por transferência de local de trabalho (art. 4º, parágrafo único)
          </label>
        </div>

        <div className="field-full actions-row">
          <button type="submit" className="btn-primary" disabled={status === "loading"}>
            {status === "loading" ? "Calculando..." : "Calcular multa proporcional"}
          </button>
        </div>
      </form>

      {status === "idle" && (
        <div className="state-box" role="status">
          <strong>Aguardando cálculo.</strong>
          <span>Informe as datas do contrato e a saída para conferir a proporcionalidade.</span>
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
          headlineLabel="Multa proporcional calculada"
          headlineValue={formatCents(result.multa_devida_cents)}
          metrics={[
            { label: "Multa cheia base", value: formatCents(result.multa_base_cents) },
            {
              label: "Dias cumpridos / totais",
              value: `${result.dias_cumpridos} / ${result.dias_totais}`,
            },
            { label: "Dias restantes", value: `${result.dias_restantes}` },
            {
              label: "Diferença vs. cobrado",
              value:
                result.diferenca_cents !== null ? formatCents(result.diferenca_cents) : "—",
            },
          ]}
          observacoes={result.observacoes}
        />
      )}
    </div>
  );
}
