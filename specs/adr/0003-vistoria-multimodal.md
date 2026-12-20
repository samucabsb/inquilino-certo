# ADR 0003 — Vistoria Inteligente Multimodal (T3 + Condicional Multimodal)

- **Status:** `[Aprovado]`
- **Data:** 2026-12-20

## Contexto
A Fase 3 adiciona comparação de pares de fotos (*entrada* × *saída*) por ambiente para apoiar contestação objetiva de avarias (Lei nº 8.245/1991, art. 23, III — desgaste natural vs. possível dano novo). O ambiente local de referência possui `15,9 GB RAM`, GPU integrada (`Intel HD Graphics 4600`, inferência em CPU) e `14,7 GB` livres em disco.

## Decisão
1. **Modelo de visão local recomendado:** **`qwen2.5vl:3b`** (~3,2 GB, melhor equilíbrio entre precisão visual/OCR e tamanho), com **`moondream`** (~1,7 GB) como alternativa ultraleve em CPU e **`stub`** determinístico para CI/`k6`.
2. **EXIF/GPS/XMP stripper em nível de bytes (stdlib puro):** remove metadados sensíveis de JPEG (`APP1`–`APP15`, `COM`), PNG (`eXIf`, `tEXt`, `iTXt`, `zTXt`) e WebP (`EXIF`, `XMP `) **sem** adicionar `Pillow`/`libvips` ao runtime.
3. **Anti-OOM pré-body:** `asyncio.BoundedSemaphore` adquirido **antes** de ler o multipart (`503 Retry-After: 5` sob saturação). Limite de até **5 pares** por envio e **4 MB por imagem**, estritamente em memória (zero arquivo gravado em disco/DB).
4. **Short-circuit determinístico:** se as imagens de entrada e saída tiverem o mesmo `SHA-256` pós-sanitização, retorna `Confere` em < 1ms sem acionar LLM de visão.
5. **Relatório profissional sem biblioteca pesada:** exportação nativa em **Markdown copiável**, **JSON estruturado** e **`window.print()` com `@media print` A4**, sem instalar ReportLab/WeasyPrint.

## Consequências
- **Positivas:** zero CVE de codec C (`Pillow`/`libvips`), zero vazamento de GPS residencial, zero bloat em disco/Git, custo ~\$0 local.
- **Trade-offs:** inferência visual em CPU com `qwen2.5vl:3b` é mais lenta que em GPU dedicada; timeouts explícitos (`30s`) e degradação graciosa preservam as notas do usuário.
