import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { formatCents, formatDecimalBr, parseBrlToCents } from "./utils/format";

describe("format utils", () => {
  it("converte BRL para centavos sem float", () => {
    expect(parseBrlToCents("2.500,50")).toBe(250050);
    expect(parseBrlToCents("R$ 100")).toBe(10000);
    expect(parseBrlToCents("2500.05")).toBe(250005);
    expect(parseBrlToCents("abc")).toBeNull();
    expect(formatCents(250050)).toContain("2.500,50");
    expect(formatDecimalBr("4.2644")).toBe("4,2644");
  });
});

describe("App — 4 estados e acessibilidade", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }));
      }
      if (url.includes("/api/v1/indices")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              version: "2026-11",
              fonte: "BCB",
              coletado_em_utc: "2026-12-20T00:00:00Z",
              sha256: "abcdef0123456789",
              series_disponiveis: { IPCA: ["2025-01"], "IGP-M": ["2025-01"] },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/v1/simulacoes")) {
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }));
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            simulacao_id: "sim-1",
            veredito: "Confere",
            indice: "IPCA",
            snapshot_version: "2026-11",
            snapshot_sha256: "abcdef0123456789",
            aluguel_atual_cents: 250000,
            novo_aluguel_cents: 260650,
            valor_cobrado_cents: null,
            diferenca_cents: null,
            fator_acumulado: "1.0426",
            variacao_acumulada_percentual: "4.2600",
            aplicou_deflacao: false,
            memoria_mensal: [
              { competencia: "2025-01", variacao_percentual: "0.16", fator_acumulado: "1.0016" },
            ],
            competencias_ausentes: [],
            observacoes: ["Cálculo informativo pronto para comparar com o boleto cobrado."],
          }),
          { status: 200 },
        ),
      );
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("exibe aviso legal neutro e selo informativo quando boleto não é informado", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(screen.getByText(/não promete causa ganha/i)).toBeInTheDocument();
    const panel = screen.getByRole("tabpanel", { name: /reajuste/i });
    expect(within(panel).getByText(/Pronto para conferir/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /conferir reajuste/i }));

    await waitFor(() => {
      expect(screen.getByText(/2\.606,50/)).toBeInTheDocument();
    });
    expect(
      screen.getByRole("region", { name: /resultado: cálculo informativo/i }),
    ).toBeInTheDocument();
  });

  it("destaca campo inválido sem mostrar Tentar novamente em erro de validação", async () => {
    const user = userEvent.setup();
    render(<App />);

    const input = screen.getByLabelText(/aluguel atual/i);
    await user.clear(input);
    await user.type(input, "invalido");
    await user.click(screen.getByRole("button", { name: /conferir reajuste/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(/aluguel atual válido/i);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByRole("button", { name: /tentar novamente/i })).not.toBeInTheDocument();
  });

  it("exibe Confere quando valor cobrado no boleto é informado", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementationOnce((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }));
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });
    fetchMock.mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }));
      }
      if (url.includes("/api/v1/indices")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              version: "2026-11",
              fonte: "BCB",
              coletado_em_utc: "2026-12-20T00:00:00Z",
              sha256: "abcdef0123456789",
              series_disponiveis: { IPCA: ["2025-01"], "IGP-M": ["2025-01"] },
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            simulacao_id: "sim-boleto",
            veredito: "Confere",
            indice: "IPCA",
            snapshot_version: "2026-11",
            snapshot_sha256: "abcdef0123456789",
            aluguel_atual_cents: 250000,
            novo_aluguel_cents: 260650,
            valor_cobrado_cents: 260650,
            diferenca_cents: 0,
            fator_acumulado: "1.0426",
            variacao_acumulada_percentual: "4.2600",
            aplicou_deflacao: false,
            memoria_mensal: [],
            competencias_ausentes: [],
            observacoes: ["Valor cobrado confere com o cálculo."],
          }),
          { status: 200 },
        ),
      );
    });

    render(<App />);
    const panel = screen.getByRole("tabpanel", { name: /reajuste/i });
    await user.type(within(panel).getByLabelText(/valor cobrado no boleto/i), "2606,50");
    await user.click(within(panel).getByRole("button", { name: /conferir reajuste/i }));
    await waitFor(() => {
      expect(screen.getByRole("region", { name: /resultado: confere/i })).toBeInTheDocument();
    });
  });

  it("exibe estado de erro acionável (RFC 9457) quando API falha", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }));
      }
      if (url.includes("/api/v1/indices")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              version: "2026-11",
              fonte: "BCB",
              coletado_em_utc: "",
              sha256: "abc",
              series_disponiveis: {},
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }));
      }
      if (url.includes("/api/v1/calculos/reajuste")) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Serviço temporariamente indisponível." }), {
            status: 503,
          }),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }));
    });

    render(<App />);
    await user.click(screen.getByRole("button", { name: /conferir reajuste/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Serviço temporariamente indisponível.");
    });
    expect(screen.getByRole("button", { name: /tentar novamente/i })).toBeInTheDocument();
  });

  it("exibe empty state com CTA no histórico e navega para reajuste", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: /histórico/i }));
    await waitFor(() => {
      expect(screen.getByText(/Nenhuma simulação salva ainda/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /simular reajuste agora/i }));
    expect(screen.getByRole("heading", { name: /reajuste anual/i })).toBeInTheDocument();
  });

  it("carrega página seguinte do histórico via cursor (Carregar mais)", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(
          new Response(JSON.stringify({ detail: "Sem sessão." }), { status: 401 }),
        );
      }
      if (url.includes("/api/v1/indices")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              version: "2026-11",
              fonte: "BCB",
              coletado_em_utc: "2026-12-20T00:00:00Z",
              sha256: "abc",
              series_disponiveis: { IPCA: ["2025-01"], "IGP-M": ["2025-01"] },
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("cursor=cur-page-2")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: "sim-2",
                  kind: "multa_rescisao",
                  veredito: "Diverge",
                  summary: "Multa página 2",
                  created_at_utc: "2026-12-20T00:00:00Z",
                },
              ],
              next_cursor: null,
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/api/v1/simulacoes")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  id: "sim-1",
                  kind: "reajuste",
                  veredito: "Confere",
                  summary: "Reajuste página 1",
                  created_at_utc: "2026-12-20T01:00:00Z",
                },
              ],
              next_cursor: "cur-page-2",
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    render(<App />);
    await user.click(screen.getByRole("tab", { name: /histórico/i }));
    await waitFor(() => {
      expect(screen.getByText("Reajuste página 1")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /carregar mais/i }));
    await waitFor(() => {
      expect(screen.getByText("Multa página 2")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /carregar mais/i })).not.toBeInTheDocument();
  });
});
