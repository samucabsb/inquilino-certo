import type { components } from "./schema";

export type IndexInfoResponse = components["schemas"]["IndexInfoResponse"];
export type ReajusteRequest = components["schemas"]["ReajusteRequest"];
export type ReajusteResponse = components["schemas"]["ReajusteResponse"];
export type MultaRescisaoRequest = components["schemas"]["MultaRescisaoRequest"];
export type MultaRescisaoResponse = components["schemas"]["MultaRescisaoResponse"];
export type AtrasoRequest = components["schemas"]["AtrasoRequest"];
export type AtrasoResponse = components["schemas"]["AtrasoResponse"];
export type SimulationListResponse = components["schemas"]["SimulationListResponse"];
export type Verdict = components["schemas"]["Verdict"];
export type ExtractContractResponse = components["schemas"]["ExtractContractResponse"];
export type AuditContractRequest = components["schemas"]["AuditContractRequest"];
export type AuditContractResponse = components["schemas"]["AuditContractResponse"];
export type AuthUserResponse = components["schemas"]["AuthUserResponse"];
export type AuthCredentialsRequest = components["schemas"]["AuthCredentialsRequest"];
export type VistoriaResponse = components["schemas"]["VistoriaResponse"];

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  instance?: string;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const REQUEST_TIMEOUT_MS = 10_000;
const EXTRACT_TIMEOUT_MS = 25_000;
// Alinhado com AUDIT_GRAPH_TIMEOUT_SECONDS=50.0 (+5s margem de rede)
const AUDIT_TIMEOUT_MS = 55_000;
const VISTORIA_TIMEOUT_MS = 105_000;

async function requestJson<T>(
  url: string,
  init?: RequestInit,
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      ...init,
      credentials: "same-origin",
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
    });

    if (!response.ok) {
      let detail = "Não foi possível concluir a solicitação. Tente novamente.";
      try {
        const problem = (await response.json()) as ProblemDetails;
        if (problem.detail) detail = problem.detail;
      } catch {
        // Mantém mensagem amigável padrão
      }
      throw new ApiError(detail, response.status);
    }

    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError("A consulta demorou demais. Verifique a conexão e tente novamente.", 408);
    }
    throw new ApiError(
      "Sem conexão com o servidor. Confira se a API está ativa e tente novamente.",
      0,
    );
  } finally {
    window.clearTimeout(timer);
  }
}

export function fetchIndices(): Promise<IndexInfoResponse> {
  return requestJson<IndexInfoResponse>("/api/v1/indices");
}

export function calcularReajusteApi(
  payload: ReajusteRequest,
  idempotencyKey?: string,
): Promise<ReajusteResponse> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  return requestJson<ReajusteResponse>("/api/v1/calculos/reajuste", {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
}

export function calcularMultaRescisaoApi(
  payload: MultaRescisaoRequest,
  idempotencyKey?: string,
): Promise<MultaRescisaoResponse> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  return requestJson<MultaRescisaoResponse>("/api/v1/calculos/multa-rescisao", {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
}

export function calcularAtrasoApi(
  payload: AtrasoRequest,
  idempotencyKey?: string,
): Promise<AtrasoResponse> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  return requestJson<AtrasoResponse>("/api/v1/calculos/atraso", {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
}

export function fetchSimulacoes(
  limit = 20,
  cursor?: string | null,
): Promise<SimulationListResponse> {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (cursor) qs.set("cursor", cursor);
  return requestJson<SimulationListResponse>(`/api/v1/simulacoes?${qs.toString()}`);
}

async function requestMultipart<T>(
  url: string,
  form: FormData,
  fallbackMessage: string,
  timeoutMs: number,
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      body: form,
      signal: controller.signal,
    });
    if (!response.ok) {
      let detail = fallbackMessage;
      try {
        const problem = (await response.json()) as ProblemDetails;
        if (problem.detail) detail = problem.detail;
      } catch {
        // mantém mensagem padrão
      }
      throw new ApiError(detail, response.status);
    }
    return (await response.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError("O processamento demorou demais. Tente novamente em instantes.", 408);
    }
    throw new ApiError(
      "Sem conexão com o servidor. Confira se a API está ativa e tente novamente.",
      0,
    );
  } finally {
    window.clearTimeout(timer);
  }
}

export function extrairContratoApi(input: {
  texto?: string;
  arquivo?: File | null;
}): Promise<ExtractContractResponse> {
  const form = new FormData();
  if (input.texto && input.texto.trim()) form.append("texto", input.texto);
  if (input.arquivo) form.append("arquivo", input.arquivo);
  return requestMultipart<ExtractContractResponse>(
    "/api/v1/contratos/extrair",
    form,
    "Não foi possível extrair o contrato.",
    EXTRACT_TIMEOUT_MS,
  );
}

export function auditarContratoApi(payload: AuditContractRequest): Promise<AuditContractResponse> {
  return requestJson<AuditContractResponse>(
    "/api/v1/contratos/auditar",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    AUDIT_TIMEOUT_MS,
  );
}

export function registerApi(payload: AuthCredentialsRequest): Promise<AuthUserResponse> {
  return requestJson<AuthUserResponse>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function loginApi(payload: AuthCredentialsRequest): Promise<AuthUserResponse> {
  return requestJson<AuthUserResponse>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function logoutApi(): Promise<void> {
  await fetch("/api/v1/auth/logout", { method: "POST", credentials: "same-origin" });
}

export function fetchMeApi(): Promise<AuthUserResponse> {
  return requestJson<AuthUserResponse>("/api/v1/auth/me");
}

export async function deleteMeApi(): Promise<void> {
  const response = await fetch("/api/v1/auth/me", {
    method: "DELETE",
    credentials: "same-origin",
  });
  if (!response.ok && response.status !== 204) {
    throw new ApiError("Não foi possível excluir sua conta. Tente novamente.", response.status);
  }
}

export function compararVistoriaApi(form: FormData): Promise<VistoriaResponse> {
  return requestMultipart<VistoriaResponse>(
    "/api/v1/vistoria/comparar",
    form,
    "Não foi possível processar a vistoria.",
    VISTORIA_TIMEOUT_MS,
  );
}
