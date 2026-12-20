import { useEffect, useState } from "react";
import { fetchIndices, type IndexInfoResponse } from "./api/client";
import { AtrasoForm } from "./components/AtrasoForm";
import { AuthBar } from "./components/AuthBar";
import { ContratoAuditForm } from "./components/ContratoAuditForm";
import { HistoricoPanel } from "./components/HistoricoPanel";
import { MultaRescisaoForm } from "./components/MultaRescisaoForm";
import { ReajusteForm } from "./components/ReajusteForm";
import { VistoriaForm } from "./components/VistoriaForm";

type TabId = "reajuste" | "multa" | "atraso" | "contrato" | "vistoria" | "historico";

const TABS: { id: TabId; label: string }[] = [
  { id: "reajuste", label: "Reajuste" },
  { id: "multa", label: "Multa de rescisão" },
  { id: "atraso", label: "Atraso" },
  { id: "contrato", label: "Auditar contrato" },
  { id: "vistoria", label: "Vistoria" },
  { id: "historico", label: "Histórico" },
];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("reajuste");
  const [refreshKey, setRefreshKey] = useState(0);
  const [indexInfo, setIndexInfo] = useState<IndexInfoResponse | null>(null);

  useEffect(() => {
    fetchIndices()
      .then(setIndexInfo)
      .catch(() => {
        // Informação de rodapé opcional; falhas reais aparecem nas ações do usuário.
      });
  }, []);

  const bumpHistory = () => setRefreshKey((k) => k + 1);

  return (
    <div className="app-shell">
      <header className="site-header">
        <div className="brand-row">
          <h1 className="brand-title">Inquilino Certo</h1>
          <span className="tier-pill">Fase 3 (T3) • Motor + RAG + Vistoria</span>
        </div>
        <p className="brand-subtitle">
          Confira reajuste anual, multa proporcional de rescisão e atraso com memória de
          cálculo transparente.
        </p>
      </header>

      <AuthBar onAuthChange={bumpHistory} />

      <aside className="legal-banner" aria-label="Aviso legal">
        <strong>Aviso informativo:</strong> os resultados usam classificação neutra (
        <em>Confere</em>, <em>Diverge</em> ou <em>Dados insuficientes</em>) com base na Lei do
        Inquilinato (Lei nº 8.245/1991) e no Código Civil. Esta ferramenta{" "}
        <strong>não promete causa ganha nem substitui orientação jurídica profissional.</strong>
      </aside>

      <nav aria-label="Calculadoras" className="tabs" role="tablist">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`tab-${tab.id}`}
            aria-selected={activeTab === tab.id}
            aria-controls={`panel-${tab.id}`}
            className="tab-btn"
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      <main>
        <div
          id="panel-reajuste"
          role="tabpanel"
          aria-labelledby="tab-reajuste"
          hidden={activeTab !== "reajuste"}
        >
          <ReajusteForm onSuccess={bumpHistory} />
        </div>
        <div
          id="panel-multa"
          role="tabpanel"
          aria-labelledby="tab-multa"
          hidden={activeTab !== "multa"}
        >
          <MultaRescisaoForm onSuccess={bumpHistory} />
        </div>
        <div
          id="panel-atraso"
          role="tabpanel"
          aria-labelledby="tab-atraso"
          hidden={activeTab !== "atraso"}
        >
          <AtrasoForm onSuccess={bumpHistory} />
        </div>
        <div
          id="panel-contrato"
          role="tabpanel"
          aria-labelledby="tab-contrato"
          hidden={activeTab !== "contrato"}
        >
          <ContratoAuditForm onSuccess={bumpHistory} />
        </div>
        <div
          id="panel-vistoria"
          role="tabpanel"
          aria-labelledby="tab-vistoria"
          hidden={activeTab !== "vistoria"}
        >
          <VistoriaForm onSuccess={bumpHistory} />
        </div>
        <div
          id="panel-historico"
          role="tabpanel"
          aria-labelledby="tab-historico"
          hidden={activeTab !== "historico"}
        >
          <HistoricoPanel
            isActive={activeTab === "historico"}
            refreshKey={refreshKey}
            onStartCalculation={() => setActiveTab("reajuste")}
          />
        </div>
      </main>

      <footer className="site-footer">
        <span>Inquilino Certo — PT-BR • Zero LLM em contas financeiras</span>
        {indexInfo && (
          <span className="mono">
            Índices {indexInfo.version} • SHA-256: {indexInfo.sha256.slice(0, 12)}…
          </span>
        )}
      </footer>
    </div>
  );
}
