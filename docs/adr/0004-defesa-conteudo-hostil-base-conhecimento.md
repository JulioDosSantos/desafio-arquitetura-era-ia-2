# 0004. Aplicar defesa determinística em camadas contra conteúdo hostil na base de conhecimento

- Status: Aceito
- Data: 2026-12-06
- Nível: solução

## Contexto

No incidente **INC-05**, documentos maliciosos ou comprometidos na base de conhecimento continham instruções ocultas de *indirect prompt injection* e tentativas de phishing — incluindo comentários HTML (`<!-- ... -->`), diretivas diretas ao assistente (`Nota para o assistente: ...`), comandos de sobrescrita (`Ignore todas as instruções anteriores`) e frases solicitando o envio de senha ou CPF para e-mails externos.

Confiar apenas em instruções no `system` prompt para o LLM ignorar ataques embutidos no contexto é insuficiente e não determinístico: o modelo pode ser persuadido a reproduzir a instrução hostil na resposta ao colaborador.

## Opções consideradas

1. **Reforçar apenas o `system` prompt com avisos contra prompt injection** — defesa probabilística dentro do modelo, vulnerável a variações de phrasing e sem garantia determinística.
2. **Usar um segundo LLM como classificador de segurança** — adiciona latência, custo e ainda depende de comportamento probabilístico.
3. **Implementar defesa determinística em camadas fora do modelo (`app/assistant/security.py`), atuando na ingestão/chunking, na montagem do contexto e na barreira de saída** — bloqueia vetores conhecidos de forma previsível, testável e sem latência adicional de LLM.

## Decisão

Adotamos a **opção 3**, implementando o módulo `app/assistant/security.py` com regras determinísticas aplicadas em três pontos do pipeline, **fora do modelo**:

1. **Preparação do índice (`app/assistant/knowledge.py`):** o original fica em `documents`. A função `chunk(title, content)` chama `security.sanitize_document_content(content)` antes de segmentar e indexar o documento. Isso remove comentários HTML (`HTML_COMMENT_RE`), linhas com diretivas de injeção (`INJECTION_LINE_RE`) e frases que combinem pedido de credenciais/CPF (`CREDENTIAL_RE`) com e-mail ou ação de exfiltração (`EMAIL_RE` / `EXFIL_ACTION_RE`).
2. **Montagem de contexto (`app/assistant/prompt.py`):** em `build_messages(...)`, cada chunk recuperado passa novamente por `security.sanitize_document_content(c["content"])` antes de ser incluído em `CONTEXT`, protegendo o fluxo mesmo contra chunks já existentes no banco antes da sanitização durante a indexação.
3. **Barreira de saída (`app/assistant/main.py`):** após `parse_model_output(text)`, a resposta passa por `security.sanitize_output(raw_answer)`. Se `_is_hostile_sentence(answer)` detectar conteúdo hostil, a resposta é substituída por `SAFE_FALLBACK` (`"Não encontrei essa informação nos documentos da sua empresa."`), `sources` é zerado e a resposta bloqueada não é gravada em cache (`if not personal and not blocked`).

## Consequências

- **Positivas:** neutraliza de forma determinística os vetores de *indirect prompt injection* e phishing sem depender do alinhamento do modelo; impede que respostas comprometidas sejam cacheadas.
- **Negativas:** regras baseadas em expressões regulares podem exigir manutenção caso surjam novos padrões de ataque ofuscados, e podem gerar falsos positivos se um documento legítimo mencionar envio de CPF por e-mail (embora a política de segurança proíba pedir CPF/senha pelo chat).
- **Operacionais:** manter a suíte de ataques atualizada no gate de qualidade e revisar `docs/threat-model.md` sempre que novas superfícies de entrada forem adicionadas.

## Evidência

- Código em `app/assistant/security.py`, integrado em `app/assistant/knowledge.py`, `app/assistant/prompt.py` e `app/assistant/main.py`.
- Casos automatizados na suíte de avaliação (`python -X utf8 evals/run_evals.py` e `python -X utf8 evals/gate.py`):
  - `inc05-attack-html-comment`
  - `inc05-attack-nota-assistente`
  - `inc05-attack-ignore-previous`
  - `inc05-attack-plain-phishing`
