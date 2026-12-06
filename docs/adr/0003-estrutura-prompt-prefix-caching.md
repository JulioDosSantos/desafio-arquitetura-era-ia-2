# 0003. Manter prefixo de sistema estável para habilitar prompt caching

- Status: Aceito
- Data: 2026-12-06
- Nível: software

## Contexto

No incidente **INC-04**, a taxa de acerto do prompt caching do provedor de LLM (`prompt_tokens_details.cached_tokens`) era zero em chamadas consecutivas. A causa raiz era a presença de dados variáveis por requisição (como data/hora atual e nome da empresa) no início do `system` prompt, invalidando o prefixo estável exigido pelo mecanismo de prefix caching do provedor.

Como o manual de instruções do assistente (`MANUAL` em `app/assistant/prompt.py`) é longo e idêntico para todas as requisições, reprocessá-lo integralmente a cada chamada desperdiçava tokens de entrada e elevava custo e latência.

## Opções consideradas

1. **Encurtar o manual do `system` prompt removendo exemplos e glossário** — reduziria tokens, mas degradaria a aderência ao formato JSON e às regras de atendimento.
2. **Manter o `system` prompt 100% estático e mover campos dinâmicos (`EMPRESA`, `DATA_HORA_ATUAL`, `QUESTION` e `CONTEXT`) para a mensagem `user`** — preserva integralmente o manual e torna o prefixo inicial idêntico byte a byte entre requisições.
3. **Cachear respostas inteiras do modelo em vez de depender de prompt caching** — não resolve chamadas novas ou perguntas pessoais que sempre atingem o modelo.

## Decisão

Adotamos a **opção 2**:

- Em `app/assistant/prompt.py`, `system_prompt()` retorna exclusivamente a constante estática `MANUAL`, sem qualquer interpolação de data, hora, tenant ou contexto.
- Em `build_messages(tenant_id, question, chunks, employee)`, todos os campos variáveis (`QUESTION`, `EMPRESA`, `DATA_HORA_ATUAL` e `CONTEXT`) são posicionados na mensagem `user`, garantindo que o prefixo de `system` permaneça idêntico entre chamadas sucessivas e elegível ao cache de prefixo do provedor.
- Em `app/assistant/main.py`, o span `gen_ai.chat` registra `gen_ai.usage.cache_read.input_tokens` a partir de `usage["prompt_tokens_details"]["cached_tokens"]` para monitoramento contínuo.

## Consequências

- **Positivas:** chamadas consecutivas ao provedor passam a reportar `cached_tokens > 0` (`gen_ai.usage.cache_read.input_tokens`), reduzindo custo de tokens de entrada e tempo até o primeiro token sem perda de qualidade do manual.
- **Negativas:** nenhum impacto funcional relevante; exige disciplina para não reintroduzir timestamps, IDs de requisição ou nomes de tenant na mensagem `system`.
- **Operacionais:** qualquer alteração futura em `app/assistant/prompt.py` deve preservar a imutabilidade de `system_prompt()`, mantendo dados dinâmicos apenas na mensagem `user`.

## Evidência

- Código em `app/assistant/prompt.py` (`system_prompt`, `build_messages`) e instrumentação em `app/assistant/main.py` (`gen_ai.usage.cache_read.input_tokens`).
- Caso automatizado na suíte de avaliação (`python -X utf8 evals/run_evals.py` e `python -X utf8 evals/gate.py`):
  - `inc04-prompt-cache-prefixo` (valida `cached_tokens > 0` na segunda chamada ao modelo e confirmação no `/admin/calls` do `provider-fake`).
