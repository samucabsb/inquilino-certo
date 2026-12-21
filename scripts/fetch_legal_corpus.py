"""Extrai e valida corpus legal compilado oficial (Planalto) com SHA-256 canônico (LF).

Fontes oficiais:
- Lei nº 8.245/1991 (texto compilado): l8245compilado.htm
- Código Civil — Lei nº 10.406/2002 (texto compilado): l10406compilada.htm

Nota: Súmulas do STJ ficam fora do PR 6 (scon.stj.jus.br retornou HTTP 403 e
dadosabertos.web.stj.jus.br não expõe dataset de súmulas).
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

L8245_URL = "https://www.planalto.gov.br/ccivil_03/leis/l8245compilado.htm"
CC2002_URL = "https://www.planalto.gov.br/ccivil_03/leis/2002/l10406compilada.htm"

L8245_TARGET_ARTICLES = (
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    23,
    24,
    25,
    26,
    27,
    28,
    29,
    30,
    31,
    32,
    33,
    35,
    36,
    37,
    38,
    39,
    40,
    41,
    42,
    43,
    44,
    45,
    46,
    47,
    48,
    49,
    50,
    51,
    52,
    53,
    54,
    55,
    56,
    57,
    58,
    59,
    62,
    63,
)

CC2002_TARGET_ARTICLES = (
    389,
    394,
    395,
    396,
    397,
    404,
    405,
    406,
    408,
    412,
    413,
    565,
    566,
    567,
    569,
    571,
    572,
    573,
    575,
    578,
    *range(1331, 1359),
)

_STRIKE_RE = re.compile(
    r"<(?:strike|s|del)\b[^>]*>.*?</(?:strike|s|del)>",
    flags=re.I | re.S,
)
_SCRIPT_STYLE_RE = re.compile(r"<(?:script|style)\b[^>]*>.*?</(?:script|style)>", flags=re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_ART_START_RE = re.compile(
    r"(?:^|\n)\s*Art\.\s*(\d+(?:\.\d{3})*)(?:º|°|o)?\s*(?:-\s*[A-Z])?[.\s]",
    flags=re.M,
)
_TRAILING_HEADING_RE = re.compile(
    r"\s+(?:(?:T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|SUBSE[ÇC][ÃA]O|LIVRO)\s+"
    r"(?:[IVXLCDM]+|\d+).*|"
    r"(?:Das|Dos|Da|Do)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][^\.]{2,60})$",
    flags=re.S,
)


def _fetch_planalto_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; InquilinoCerto/1.2)",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        raw: bytes = resp.read()
    # Planalto HTML usa Windows-1252 (cp1252); cai para latin-1 se necessário.
    try:
        decoded = raw.decode("cp1252")
    except UnicodeDecodeError:
        decoded = raw.decode("latin-1")

    cleaned = _SCRIPT_STYLE_RE.sub(" ", decoded)
    cleaned = _STRIKE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"</?(?:p|div|br|tr|h[1-6]|li)\b[^>]*>", "\n", cleaned, flags=re.I)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = cleaned.replace("\xa0", " ").replace("\r", "")
    lines = [re.sub(r"\s+", " ", line).strip() for line in cleaned.split("\n")]
    return "\n".join(line for line in lines if line)


def _extract_articles(
    full_text: str,
    *,
    prefix: str,
    lei: str,
    url: str,
    target_nums: tuple[int, ...],
) -> list[dict[str, str]]:
    matches = list(_ART_START_RE.finditer(full_text))
    wanted = set(target_nums)
    best_by_num: dict[int, str] = {}

    for idx, match in enumerate(matches):
        raw_num = match.group(1)
        num = int(raw_num.replace(".", ""))
        if num not in wanted:
            continue
        start = match.start()
        if full_text[start] == "\n":
            start += 1
        # Ignora artigos de emendas com sufixo -A (ex.: Art. 54-A) no lugar do caput
        header_probe = full_text[start : start + 24]
        if re.match(r"Art\.\s*\d+(?:\.\d{3})*-[A-Z]", header_probe):
            continue
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(full_text)
        chunk = re.sub(r"\s+", " ", full_text[start:end]).strip()
        # Remove ruído de cabeçalhos de seção/capítulo vazados ao final do artigo
        for _ in range(3):
            next_chunk = _TRAILING_HEADING_RE.sub("", chunk).strip()
            if next_chunk == chunk:
                break
            chunk = next_chunk
        chunk = re.sub(
            r"\s+(?:(?:SE[ÇC][ÃA]O|CAP[ÍI]TULO|SUBSE[ÇC][ÃA]O|T[ÍI]TULO|LIVRO)\b.*|"
            r"(?:Seção|Capítulo|Subseção|Título|Livro)\s+[IVXLCDM\d]+.*|"
            r"Produção de efeitos.*)$",
            "",
            chunk,
        ).strip()

        if ("(Revogado)" in chunk or "(VETADO)" in chunk) and len(chunk) < 120:
            continue
        if len(chunk) < 35:
            continue
        # Mantém a ocorrência mais completa (evita capturas curtas de remissões)
        prev = best_by_num.get(num)
        if prev is None or len(chunk) > len(prev):
            best_by_num[num] = chunk

    articles: list[dict[str, str]] = []
    for num in target_nums:
        texto = best_by_num.get(num)
        if not texto:
            continue
        art_label = f"Art. {num:,}".replace(",", ".")
        articles.append(
            {
                "id": f"{prefix}-art-{num}",
                "lei": lei,
                "artigo": art_label,
                "citacao": f"{lei}, art. {num:,}".replace(",", "."),
                "url": url,
                "texto": texto,
            }
        )
    return articles


def _compute_articles_sha256(articles: list[dict[str, str]]) -> str:
    canonical = json.dumps(
        articles,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def main() -> int:
    print("Baixando Lei 8.245/1991 compilada (Planalto)...")
    l8245_text = _fetch_planalto_text(L8245_URL)
    l8245_arts = _extract_articles(
        l8245_text,
        prefix="l8245",
        lei="Lei nº 8.245/1991",
        url=L8245_URL,
        target_nums=L8245_TARGET_ARTICLES,
    )

    print("Baixando Código Civil (Lei 10.406/2002) compilado (Planalto)...")
    cc_text = _fetch_planalto_text(CC2002_URL)
    cc_arts = _extract_articles(
        cc_text,
        prefix="cc2002",
        lei="Código Civil (Lei nº 10.406/2002)",
        url=CC2002_URL,
        target_nums=CC2002_TARGET_ARTICLES,
    )

    articles = [*l8245_arts, *cc_arts]
    for art in articles:
        texto = art["texto"]
        if "[...]" in texto:
            raise RuntimeError(f"Truncamento [...] encontrado em {art['id']}")
        if "Ã§" in texto or "\ufffd" in texto:
            raise RuntimeError(f"Mojibake encontrado em {art['id']}")

    sha256 = _compute_articles_sha256(articles)
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    version = f"{datetime.now(UTC).strftime('%Y-%m-%d')}-compilado-v1.2"
    payload = {
        "schema_version": "1.2",
        "version": version,
        "fonte": "Presidência da República — Planalto (texto compilado vigente)",
        "coletado_em_utc": now_iso,
        "artigos": articles,
        "sha256": sha256,
    }
    out_path = Path("data/legal_corpus.json")
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"OK: {len(articles)} artigos ({len(l8245_arts)} L8245 + {len(cc_arts)} CC) | "
        f"{out_path.stat().st_size} bytes | sha256={sha256}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
