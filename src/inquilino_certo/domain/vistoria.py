"""Modelos puros e geração de relatório neutro de vistoria (art. 23, III, Lei 8.245/91)."""

from __future__ import annotations

from dataclasses import dataclass

from inquilino_certo.domain.models import Verdict


@dataclass(frozen=True, slots=True)
class VistoriaItemResult:
    ambiente: str
    veredito: Verdict
    classificacao: str
    descricao: str
    observacao_usuario: str
    entrada_sha256: str
    saida_sha256: str
    metadata_bytes_removed: int
    short_circuit: bool


def aggregate_vistoria_verdict(items: list[VistoriaItemResult]) -> Verdict:
    if not items:
        return Verdict.DADOS_INSUFICIENTES
    if any(i.veredito == Verdict.DIVERGE for i in items):
        return Verdict.DIVERGE
    if any(i.veredito == Verdict.DADOS_INSUFICIENTES for i in items):
        return Verdict.DADOS_INSUFICIENTES
    return Verdict.CONFERE


def render_vistoria_markdown(
    *,
    generated_at_utc: str,
    overall_verdict: Verdict,
    items: list[VistoriaItemResult],
    provider_usado: str,
) -> str:
    """Gera relatório objetivo pronto para contestação ou registro (Markdown)."""
    lines = [
        "# Relatório Objetivo de Vistoria — Inquilino Certo",
        "",
        f"- **Data (UTC):** {generated_at_utc}",
        f"- **Veredito geral:** {overall_verdict.value}",
        f"- **Provedor de síntese visual:** {provider_usado}",
        "- **Referência legal:** Lei nº 8.245/1991, art. 23, III (restituição no estado recebido, "
        "salvas deteriorações decorrentes do uso normal).",
        "",
        "| Ambiente | Classificação | Veredito | SHA-256 Entrada / Saída |",
        "|---|---|---|---|",
    ]
    lines.extend(
        f"| {item.ambiente} | {item.classificacao} | **{item.veredito.value}** | "
        f"`{item.entrada_sha256[:12]}` / `{item.saida_sha256[:12]}` |"
        for item in items
    )
    lines.append("")
    for item in items:
        lines.append(f"## {item.ambiente} — {item.veredito.value}")
        lines.append(f"- **Análise:** {item.descricao}")
        if item.observacao_usuario:
            lines.append(f"- **Observação registrada:** {item.observacao_usuario}")
        if item.short_circuit:
            lines.append("- **Nota técnica:** imagens idênticas após sanitização (SHA-256 igual).")
        lines.append(f"- **Metadados EXIF/GPS removidos:** {item.metadata_bytes_removed} byte(s).")
        lines.append("")

    lines.append(
        "> **Aviso informativo:** este relatório tem caráter de apoio documental e não substitui "
        "laudo pericial técnico nem orientação jurídica profissional."
    )
    return "\n".join(lines)
