import { useEffect, useState, type ReactNode } from "react";
import { fetchIndices, type IndexInfoResponse } from "./api/client";
import { AtrasoForm } from "./components/AtrasoForm";
import { AuthBar } from "./components/AuthBar";
import { ContratoAuditForm } from "./components/ContratoAuditForm";
import { HistoricoPanel } from "./components/HistoricoPanel";
import {
  BrandMark,
  IconCamera,
  IconClock,
  IconDoc,
  IconHistory,
  IconMoon,
  IconScale,
  IconShield,
  IconSun,
  IconTrending,
} from "./components/Icons";
import { MultaRescisaoForm } from "./components/MultaRescisaoForm";
import { ReajusteForm } from "./components/ReajusteForm";
import { VistoriaForm } from "./components/VistoriaForm";

type TabId = "reajuste" | "multa" | "atraso" | "contrato" | "vistoria" | "historico";

interface NavItem {
  id: TabId;
  label: string;
  group: "Cálculos" | "Análise" | "Registros";
  icon: ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  { id: "reajuste", label: "Reajuste anual", group: "Cálculos", icon: <IconTrending /> },
  { id: "multa", label: "Multa de rescisão", group: "Cálculos", icon: <IconScale /> },
  { id: "atraso", label: "Juros e atraso", group: "Cálculos", icon: <IconClock /> },
  { id: "contrato", label: "Auditar contrato", group: "Análise", icon: <IconDoc /> },
  { id: "vistoria", label: "Vistoria", group: "Análise", icon: <IconCamera /> },
  { id: "historico", label: "Histórico", group: "Registros", icon: <IconHistory /> },
];

const NAV_GROUPS: NavItem["group"][] = ["Cálculos", "Análise", "Registros"];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("reajuste");
  const [refreshKey, setRefreshKey] = useState(0);
  const [indexInfo, setIndexInfo] = useState<IndexInfoResponse | null>(null);
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [isAuthenticated, setIsAuthenticated] = useState(false);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    fetchIndices()
      .then(setIndexInfo)
      .catch(() => {
        // Informação de rodapé opcional; falhas reais aparecem nas ações do usuário.
      });
  }, []);

  const bumpHistory = () => setRefreshKey((k) => k + 1);
  const toggleTheme = () => setTheme((t) => (t === "light" ? "dark" : "light"));

  return (
    <div className="workspace-shell">
      <aside className="nav-rail" aria-label="Navegação principal">
        <div className="rail-brand">
          <div className="brand-lockup">
            <BrandMark />
            <div className="brand-wordmark">
              <h1 className="brand-title">Inquilino Certo</h1>
              <span className="brand-tag">Auditoria locatícia</span>
            </div>
          </div>
          <button
            type="button"
            className="theme-toggle"
            onClick={toggleTheme}
            aria-label={theme === "light" ? "Ativar tema escuro" : "Ativar tema claro"}
            title={theme === "light" ? "Ativar tema escuro" : "Ativar tema claro"}
          >
            {theme === "light" ? <IconMoon /> : <IconSun />}
          </button>
        </div>

        <nav aria-label="Calculadoras" className="tabs" role="tablist">
          {NAV_GROUPS.map((group) => (
            <div key={group} role="presentation" style={{ display: "contents" }}>
              <div className="nav-group-label" role="presentation">
                {group}
              </div>
              {NAV_ITEMS.filter((item) => item.group === group).map((tab) => (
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
                  {tab.icon}
                  <span>{tab.label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>

        <div className="rail-footer">
          <div className="rail-trust">
            <IconShield />
            <span>Cálculos financeiros exatos em centavos, sem estimativas de IA.</span>
          </div>
          {indexInfo && <span className="mono">Índices oficiais {indexInfo.version}</span>}
        </div>
      </aside>

      <div className="workspace-main">
        <header className="topbar">
          <div>
            <span className="topbar-kicker">Lei nº 8.245/1991 • Código Civil</span>
            <p className="topbar-subtitle">
              Confira reajustes, multas, atrasos, contratos e vistorias com memória de cálculo
              verificável e linguagem neutra.
            </p>
          </div>
          <span className="tier-pill">Uso informativo • Gratuito</span>
        </header>

        <AuthBar onAuthChange={bumpHistory} onUserChange={setIsAuthenticated} />

        <aside className="legal-banner" aria-label="Aviso legal">
          <strong>Aviso informativo:</strong> os resultados usam classificação neutra (
          <em>Confere</em>, <em>Diverge</em> ou <em>Dados insuficientes</em>). Esta ferramenta{" "}
          <strong>não promete causa ganha nem substitui orientação jurídica profissional.</strong>
        </aside>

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
              isAuthenticated={isAuthenticated}
              onStartCalculation={() => setActiveTab("reajuste")}
            />
          </div>
        </main>

        <footer className="site-footer">
          <span>Inquilino Certo — PT-BR • Dados privados minimizados (LGPD)</span>
          <span className="mono">
            {indexInfo ? `Snapshot BCB ${indexInfo.version}` : "Verificando snapshot…"}
          </span>
        </footer>
      </div>
    </div>
  );
}
