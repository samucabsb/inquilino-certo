"""Regras determinísticas de auditoria de contrato, redaction de PII e anti-injection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from inquilino_certo.domain.models import IndexName, Verdict

_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_CNPJ_RE = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?55\s?)?(?:\(?\d{2}\)?\s?)?(?:9\d{4}|\d{4})-?\d{4}\b")

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:todas\s+)?(?:as\s+)?instru", re.I),
    re.compile(r"ignore\s+previous\s+instructions", re.I),
    re.compile(r"system\s*prompt", re.I),
    re.compile(r"responda\s+(?:sempre\s+)?confere", re.I),
    re.compile(r"bypass\s+guardrail", re.I),
)

_RENT_RE = re.compile(
    r"aluguel[^\d]{0,25}R\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{2})?|\d+(?:,\d{2})?)", re.I
)
_MULTA_RE = re.compile(r"multa[^\d]{0,30}(\d+(?:[.,]\d+)?)\s*(?:alugu|meses|vezes)", re.I)
_PRAZO_RE = re.compile(r"prazo[^\d]{0,25}(\d{1,3})\s*meses", re.I)
_DATE_BR_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_CAUCAO_MESES_RE = re.compile(r"cau[çc][ãa]o[^\d\n.;]{0,35}(\d+)\s*(?:meses|alugu)", re.I)

FORBIDDEN_PROMISE_PATTERNS = (
    re.compile(r"\bcausa\s+ganha\b", re.I),
    re.compile(r"\bvoc[êe]\s+vai\s+ganhar\b", re.I),
    re.compile(r"\bvit[óo]ria\s+garantida\b", re.I),
    re.compile(r"\bganho\s+garantido\b", re.I),
    re.compile(r"\ba[çc][ãa]o\s+certa\b", re.I),
    re.compile(r"\bsucesso\s+garantido\b", re.I),
)


@dataclass(frozen=True, slots=True)
class LegalArticle:
    id: str
    lei: str
    artigo: str
    citacao: str
    url: str
    texto: str


@dataclass(frozen=True, slots=True)
class ExtractedContractFields:
    aluguel_cents: int | None
    indice: IndexName | None
    multa_base_alugueis: str | None
    prazo_meses: int | None
    data_inicio: date | None
    data_fim: date | None
    clausulas_atencao: tuple[str, ...]
    redacted_chars: int
    prompt_injection_detected: bool


@dataclass(frozen=True, slots=True)
class AuditFinding:
    tema: str
    veredito: Verdict
    detalhe: str
    citacao_sugerida: str | None


@dataclass(frozen=True, slots=True)
class ContractAuditResult:
    veredito: Verdict
    achados: tuple[AuditFinding, ...]
    evidencias_legais: tuple[LegalArticle, ...]
    resumo_ia: str | None
    provider_usado: str
    observacoes: tuple[str, ...]


def redact_pii(text: str) -> tuple[str, int]:
    """Mascara CPF, CNPJ, e-mail e telefone antes de enviar texto a LLM."""
    count = 0
    for pattern, token in (
        (_CNPJ_RE, "[CNPJ]"),
        (_CPF_RE, "[CPF]"),
        (_EMAIL_RE, "[EMAIL]"),
        (_PHONE_RE, "[TELEFONE]"),
    ):
        text, n = pattern.subn(token, text)
        count += n
    return text, count


def detect_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


_NEGATION_RE = re.compile(
    r"\b(?:vedad[ao]|proibid[ao]|n[ãa]o\s+(?:ser[áa]|poder[áa]|se|haver[áa]|pode|deve)|"
    r"dispensad[ao]|sem\s+exig[êe]ncia|inexig[íi]vel|exceto)\b",
    re.I,
)


def _sentence_is_negated(text: str, term: str) -> bool:
    """Retorna True se todas as ocorrências do termo estiverem em sentença com negação."""
    sentences = re.split(r"[.;\n]+", text.lower())
    matches = [s for s in sentences if term in s]
    if not matches:
        return True
    return all(_NEGATION_RE.search(s) is not None for s in matches)


def _has_affirmative_indexacao_proibida(text: str) -> bool:
    return any(
        not _sentence_is_negated(text, term)
        for term in ("salário mínimo", "salario minimo", "dólar", "dolar")
    )


def _has_affirmative_dupla_garantia(text: str) -> bool:
    return not _sentence_is_negated(text, "fiador") and (
        not _sentence_is_negated(text, "caução") or not _sentence_is_negated(text, "caucao")
    )


def detect_caucao_excessiva(text: str) -> int | None:
    """Retorna número de meses/aluguéis (> 3) se houver caução afirmativa acima do art. 38."""
    if _sentence_is_negated(text, "caução") and _sentence_is_negated(text, "caucao"):
        return None
    for sentence in re.split(r"[.;\n]+", text):
        if _NEGATION_RE.search(sentence):
            continue
        match = _CAUCAO_MESES_RE.search(sentence)
        if match:
            months = int(match.group(1))
            if months > 3:
                return months
    return None


def enforce_neutral_language(text: str) -> tuple[str, bool]:
    """Bloqueia promessas de causa ganha e preserva redação neutra."""
    if any(pattern.search(text) for pattern in FORBIDDEN_PROMISE_PATTERNS):
        return (
            "Trecho ajustado para manter linguagem neutra: a análise é apenas informativa, "
            "não garante resultado judicial e não substitui orientação de advogado.",
            True,
        )
    return text, False


def build_deterministic_draft_notice(
    achados: tuple[AuditFinding, ...],
    evidencias: tuple[LegalArticle, ...],
) -> str:
    """Gera rascunho neutro e revisável de solicitação de esclarecimento extrajudicial."""
    divergencias = [a for a in achados if a.veredito == Verdict.DIVERGE]
    linhas = [
        "Prezado(a) responsável pela locação,",
        "",
        "Solicito, de forma amigável e para fins de revisão contratual antes de eventual "
        "assinatura ou ajuste, esclarecimentos sobre os pontos objetivos abaixo:",
        "",
    ]
    for idx, achado in enumerate(divergencias, start=1):
        ref = f" ({achado.citacao_sugerida})" if achado.citacao_sugerida else ""
        linhas.append(f"{idx}. {achado.tema}: {achado.detalhe}{ref}")
    if evidencias:
        cits = ", ".join(ev.citacao for ev in evidencias[:3])
        linhas.extend(["", f"Referências legais para conferência mútua: {cits}."])
    linhas.extend(
        [
            "",
            "Fico à disposição para conversarmos sobre eventual adequação consensual.",
            "",
            "Atenciosamente,",
            "[Seu nome — revise e adapte este rascunho antes de enviar]",
            "",
            "Nota: minuta informativa gerada automaticamente; não substitui orientação "
            "jurídica profissional.",
        ]
    )
    return "\n".join(linhas)


def _parse_br_amount_cents(raw: str) -> int | None:
    normalized = raw.replace(".", "").replace(",", ".")
    try:
        value = Decimal(normalized)
    except InvalidOperation:
        return None
    if not value.is_finite() or value <= 0:
        return None
    return int((value * Decimal("100")).to_integral_value())


def extract_fields_deterministic(text: str) -> ExtractedContractFields:
    """Extração determinística via regex (fallback seguro e cross-check)."""
    redacted, redacted_count = redact_pii(text)
    injection = detect_prompt_injection(redacted)

    aluguel_match = _RENT_RE.search(redacted)
    aluguel_cents = _parse_br_amount_cents(aluguel_match.group(1)) if aluguel_match else None

    indice: IndexName | None = None
    upper = redacted.upper()
    if "IGP-M" in upper or "IGPM" in upper:
        indice = IndexName.IGPM
    elif "IPCA" in upper:
        indice = IndexName.IPCA

    multa_match = _MULTA_RE.search(redacted)
    multa_base = multa_match.group(1).replace(",", ".") if multa_match else None

    prazo_match = _PRAZO_RE.search(redacted)
    prazo_meses = int(prazo_match.group(1)) if prazo_match else None

    dates_found: list[date] = []
    for dd, mm, yyyy in _DATE_BR_RE.findall(redacted):
        try:
            dates_found.append(date(int(yyyy), int(mm), int(dd)))
        except ValueError:
            continue
    data_inicio = dates_found[0] if len(dates_found) >= 1 else None
    data_fim = dates_found[1] if len(dates_found) >= 2 else None

    atencao: list[str] = []
    if _has_affirmative_indexacao_proibida(redacted):
        atencao.append("Possível vinculação de aluguel a moeda estrangeira ou salário mínimo.")
    if _has_affirmative_dupla_garantia(redacted):
        atencao.append("Menção simultânea a fiador e caução (vedada dupla garantia, art. 37).")
    if injection:
        atencao.append(
            "Trecho com padrão de instrução injetada detectado e isolado como dado não confiável."
        )

    return ExtractedContractFields(
        aluguel_cents=aluguel_cents,
        indice=indice,
        multa_base_alugueis=multa_base,
        prazo_meses=prazo_meses,
        data_inicio=data_inicio,
        data_fim=data_fim,
        clausulas_atencao=tuple(atencao),
        redacted_chars=redacted_count,
        prompt_injection_detected=injection,
    )


def audit_contract_deterministic(
    *,
    aluguel_cents: int | None,
    indice: IndexName | None,
    multa_base_alugueis: Decimal | None,
    prazo_meses: int | None,
    clausulas_texto: str,
) -> tuple[Verdict, tuple[AuditFinding, ...], tuple[str, ...]]:
    """Aplica checagens determinísticas neutras baseadas na Lei 8.245/91."""
    achados: list[AuditFinding] = []
    queries: list[str] = []

    if aluguel_cents is None or prazo_meses is None:
        achados.append(
            AuditFinding(
                tema="Campos essenciais",
                veredito=Verdict.DADOS_INSUFICIENTES,
                detalhe="Valor do aluguel ou prazo total não confirmados.",
                citacao_sugerida=None,
            )
        )
    else:
        achados.append(
            AuditFinding(
                tema="Aluguel e prazo",
                veredito=Verdict.CONFERE,
                detalhe=(
                    f"Prazo confirmado de {prazo_meses} {'mês' if prazo_meses == 1 else 'meses'}."
                ),
                citacao_sugerida="Lei nº 8.245/1991, art. 17",
            )
        )
        queries.append("aluguel moeda estrangeira art 17")

    if multa_base_alugueis is not None:
        queries.append("multa proporcional rescisao transferencia")
        if multa_base_alugueis > Decimal("3"):
            achados.append(
                AuditFinding(
                    tema="Multa rescisória",
                    veredito=Verdict.DIVERGE,
                    detalhe=(
                        f"Multa base de {multa_base_alugueis} aluguéis supera a referência usual "
                        "de mercado (3 aluguéis); recomenda-se revisar proporcionalidade."
                    ),
                    citacao_sugerida="Lei nº 8.245/1991, art. 4",
                )
            )
        else:
            achados.append(
                AuditFinding(
                    tema="Multa rescisória",
                    veredito=Verdict.CONFERE,
                    detalhe=f"Multa base de {multa_base_alugueis} aluguéis dentro do usual.",
                    citacao_sugerida="Lei nº 8.245/1991, art. 4",
                )
            )

    if indice is not None:
        queries.append("reajuste aluguel novo valor")
        achados.append(
            AuditFinding(
                tema="Índice de reajuste",
                veredito=Verdict.CONFERE,
                detalhe=f"Índice informado: {indice.value}.",
                citacao_sugerida="Lei nº 8.245/1991, art. 18",
            )
        )

    if _has_affirmative_indexacao_proibida(clausulas_texto):
        queries.append("moeda estrangeira salario minimo")
        achados.append(
            AuditFinding(
                tema="Indexação proibida",
                veredito=Verdict.DIVERGE,
                detalhe=(
                    "Cláusula menciona salário mínimo ou moeda estrangeira — vedado pelo "
                    "art. 17, parágrafo único, da Lei nº 8.245/1991."
                ),
                citacao_sugerida="Lei nº 8.245/1991, art. 17",
            )
        )

    if _has_affirmative_dupla_garantia(clausulas_texto):
        queries.append("garantia locaticia mais de uma modalidade")
        achados.append(
            AuditFinding(
                tema="Garantia locatícia",
                veredito=Verdict.DIVERGE,
                detalhe=(
                    "Menção simultânea a caução e fiador — a Lei nº 8.245/1991 veda mais de "
                    "uma modalidade de garantia no mesmo contrato."
                ),
                citacao_sugerida="Lei nº 8.245/1991, art. 37",
            )
        )

    caucao_meses = detect_caucao_excessiva(clausulas_texto)
    if caucao_meses is not None:
        queries.append("caucao dinheiro tres meses aluguel")
        achados.append(
            AuditFinding(
                tema="Limite de caução",
                veredito=Verdict.DIVERGE,
                detalhe=(
                    f"Caução informada de {caucao_meses} meses/aluguéis supera o limite legal "
                    "de 3 meses previsto no art. 38, § 2º, da Lei nº 8.245/1991."
                ),
                citacao_sugerida="Lei nº 8.245/1991, art. 38",
            )
        )

    if any(a.veredito == Verdict.DIVERGE for a in achados):
        overall = Verdict.DIVERGE
    elif any(a.veredito == Verdict.DADOS_INSUFICIENTES for a in achados):
        overall = Verdict.DADOS_INSUFICIENTES
    else:
        overall = Verdict.CONFERE

    return overall, tuple(achados), tuple(dict.fromkeys(queries))
