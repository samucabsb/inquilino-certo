# Especificação — Fase 3 (`T3` + Condicional Multimodal): Vistoria Inteligente

- **Status:** `[Aprovado]`
- **Base legal principal:** Lei nº 8.245/1991, art. 23, III (restituição no estado recebido, salvas deteriorações decorrentes do uso normal).

## Requisitos Funcionais (`Dado / Quando / Então`)

### RF-11 — Sanitização em bytes & validação de magic bytes
- **Dado** upload de imagens nos formatos `JPEG`, `PNG` ou `WebP` (máx. `4 MB` por imagem, até `5 pares`),
- **Quando** recebido em `POST /api/v1/vistoria/comparar`,
- **Então** valida magic bytes reais (`FF D8 FF`, `89 50 4E 47 0D 0A 1A 0A`, `RIFF....WEBP`) rejeitando qualquer arquivo inválido/SVG/script com HTTP `422`, e remove segmentos de metadados (`APP1`–`APP15`/`COM`, `eXIf`/`tEXt`/`iTXt`/`zTXt`, `EXIF`/`XMP `) em nível de bytes **antes** de enviar ao gateway.

### RF-12 — Anti-OOM pré-body (`BoundedSemaphore`)
- **Dado** requisições simultâneas acima da capacidade configurada (`VISTORIA_MAX_CONCURRENT`, padrão `2`),
- **Quando** nova requisição chegar em `POST /api/v1/vistoria/comparar`,
- **Então** responde HTTP `503` (RFC 9457) com cabeçalho `Retry-After: 5` **antes** de ler o corpo multipart.

### RF-13 — Comparação neutra + short-circuit SHA-256
- **Dado** par (*entrada* × *saída*) de um ambiente,
- **Quando** os bytes pós-sanitização tiverem o mesmo `SHA-256`,
- **Então** retorna `Confere` sem acionar o modelo de visão (`short_circuit: true`).
- **Quando** diferentes, aciona o gateway de visão (ou fallback manual/stub) distinguindo *desgaste natural* vs. *possível avaria* com veredito neutro (`Confere` | `Diverge` | `Dados insuficientes`), citando `Lei nº 8.245/1991, art. 23`.

### RF-14 — Relatório profissional de contestação (sem lib pesada)
- **Dado** resultado da vistoria,
- **Então** gera relatório neutro estruturado contendo data/hora UTC, tabela por ambiente, hashes `SHA-256` das fotos sanitizadas, citação legal verificável e aviso de que não substitui laudo pericial nem advogado — disponível para **copiar em Markdown**, **baixar em JSON** e **imprimir/salvar PDF via `@media print`**.
