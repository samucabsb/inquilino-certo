/** Formatação e parsing monetário em centavos inteiros (zero float em regra financeira). */

const brlFormatter = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
});

export function formatCents(cents: number): string {
  return brlFormatter.format(cents / 100);
}

export function parseBrlToCents(raw: string): number | null {
  const cleaned = raw.trim().replace(/R\$\s?/gi, "").replace(/\s+/g, "");
  if (!cleaned) return null;

  // Aceita "2500,50", "2.500,50" ou "2500.50"
  let normalized = cleaned;
  if (cleaned.includes(",")) {
    normalized = cleaned.replace(/\./g, "").replace(",", ".");
  }
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(normalized);
  if (!match) return null;

  const reais = Number.parseInt(match[1] ?? "0", 10);
  const centavosPart = (match[2] ?? "").padEnd(2, "0");
  const centavos = Number.parseInt(centavosPart, 10);
  if (!Number.isSafeInteger(reais) || !Number.isSafeInteger(centavos)) return null;
  return reais * 100 + centavos;
}

export function formatDateTimeBr(isoUtc: string): string {
  const dt = new Date(isoUtc);
  if (Number.isNaN(dt.getTime())) return isoUtc;
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
  }).format(dt);
}

export function formatDecimalBr(raw: string): string {
  return raw.replace(".", ",");
}
