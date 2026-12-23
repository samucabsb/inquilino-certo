# Roteiro de Teste de Usabilidade (Pessoas Leigas)

- **Objetivo:** validar clareza da linguagem neutra (`Confere` | `Diverge` | `Dados insuficientes`), confiança na explicação e **coletar frases reais escritas por pessoas leigas** para evoluir o subconjunto **`leigo: 2/12`** do benchmark RAG ([`evals/golden_dataset.json`](../evals/golden_dataset.json)).
- **Participantes:** 3 a 5 pessoas que já alugaram ou pretendem alugar imóvel (sem formação jurídica).
- **Duração:** 15–20 minutos por pessoa (remoto ou presencial, observação silenciosa *think-aloud*).
- **Ambiente:** https://inquilino-certo.fly.dev (modo `LLM_PROVIDER=stub` — aviso claro na sessão de que a demonstração não substitui advogado).

> **Regra obrigatória LGPD:** use **apenas dados 100% fictícios**. Nunca peça nem suba contrato real com CPF, RG, endereço, nome de locador ou comprovante bancário.

---

## Preparação (1 min)
1. Peça permissão para anotar **somente** falas, dúvidas e termos usados na busca (sem gravar rosto ou dados pessoais).
2. Abra a tela inicial em celular ou desktop (alternar ao menos 1 teste em mobile).
3. Leia em voz alta: *"Não existe resposta certa ou errada; estamos testando a clareza da ferramenta, não você. Pode falar em voz alta o que estiver pensando."*

---

## Tarefas observadas (4 tarefas)

### Tarefa 1 — Conferir reajuste anual (Motor determinístico)
- **Cenário fictício:** *"Seu aluguel atual é R\$ 2.500,00. O contrato usa IPCA de `2025-01` a `2025-12` e o proprietário cobrou R\$ 2.850,00. Descubra se a cobrança bate com o cálculo."*
- **Observar:** encontrou os campos sem ajuda? Entendeu por que saiu `Diverge` (ou `Confere`) e a diferença em reais? Percebeu a memória de cálculo mensal?

### Tarefa 2 — Buscar dúvida jurídica com as próprias palavras *(alvo: melhorar `leigo: 2/12`)*
- **Cenário fictício:** peça que a pessoa digite **exatamente como ela pesquisaria no Google ou mandaria no WhatsApp** 2 dúvidas dentre:
  - *"O dono quer vender o apartamento que eu moro — tenho direito de comprar antes?"*
  - *"Vou sair por mudança de emprego, preciso pagar multa?"*
  - *"A imobiliária pediu fiador e mais 3 meses de depósito juntos, pode?"*
  - *"O cano que estourou dentro da parede quem paga sou eu ou o dono?"*
  - *"A fachada do prédio vai ser reformada, entra no meu condomínio?"*
- **Registrar literalmente** cada frase digitada (antes de sugerir qualquer termo jurídico) e se o resultado no top-5 ajudou a responder.

### Tarefa 3 — Auditoria HITL de contrato sintético
- **Cenário fictício:** cole um trecho curto sintético (ex.: *"Prazo de 30 meses. Multa de 6 aluguéis por saída antecipada. Exige-se fiador solidário e caução de 4 aluguéis."*).
- **Observar:** a pessoa entendeu a etapa de **confirmação humana** antes da análise? Entendeu a trilha de etapas e o tom neutro da minuta (e que ela não promete causa ganha)?

### Tarefa 4 — Exclusão de conta e dados (LGPD)
- **Cenário fictício:** crie uma conta descartável (`teste-ux-1@exemplo.invalid`), confira o histórico e **exclua a própria conta/dados** no painel.
- **Observar:** encontrou o botão de exclusão facilmente? A confirmação foi clara? Sentiu segurança de que os dados foram apagados?

---

## Perguntas rápidas pós-teste (escala 1–5)
1. **Clareza da linguagem** *(1 = muito difícil / juridiquês · 5 = muito fácil de entender)*
2. **Neutralidade e confiança** *(1 = pareceu dar conselho/promessa · 5 = explicou de forma neutra e transparente com base na lei)*
3. **Utilidade prática** *(1 = não ajudaria antes de assinar · 5 = ajudaria muito antes de assinar ou contestar)*

---

## Tabela de registro (preencher após as sessões)

| # | Perfil (mobile/desktop) | Frase literal digitada na Tarefa 2 | Artigo esperado | Achou no top-5? | Nota clareza (1–5) | Nota neutralidade (1–5) | Nota utilidade (1–5) | Atrito observado |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | | | | | | | | |
| 2 | | | | | | | | |
| 3 | | | | | | | | |
| 4 | | | | | | | | |
| 5 | | | | | | | | |

> **Próximo passo após coletar 3–5 sessões:** anonimizar e converter as frases reais que falharam no top-5 em novos casos do `evals/golden_dataset.json` (atualizando `holdouts.sha256.json`) para orientar a decisão baseada em dados entre expansão de consulta vs. embedding multilíngue (`bge-m3`).
