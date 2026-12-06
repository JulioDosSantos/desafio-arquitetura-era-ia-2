# INC-04 — Custo com IA triplicou sem erros por quebra do prefix caching

## 1. Reprodução na v1 pela borda (`localhost:8000`)

1. Enviar duas perguntas distintas ao modelo (sem acerto de cache de resposta) e inspecionar os tokens em cache reportados pelo `provider-fake` em `/admin/calls`:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Com quantos dias de antecedência preciso pedir férias?"}'

curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Posso vender parte das minhas férias?"}'

curl -s "http://localhost:8090/admin/calls?last=5"
```

## 2. O que foi observado na v1

No baseline da v1 (`evals/baselines/v1-baseline.json`, item `inc04-prompt-cache-prefixo`):

- `last_answer_cached_tokens=0` na chamada subsequente ao `provider-fake` (`GET /admin/calls`).

Embora o manual do sistema (`MANUAL`) fosse idêntico em todas as requisições, o provider nunca reaproveitava o prefixo em cache (`cached_tokens == 0`), cobrando 100% dos tokens de entrada a cada chamada e elevando o custo diário de US$ 1,59 para US$ 5,43 sem gerar erros de aplicação.

## 3. Causa raiz na v1

- **`app/assistant/prompt.py`** (commit `465b4ef`): a função `system_prompt()` inseria o timestamp dinâmico `datetime.now(BRT).isoformat()` (com precisão de microssegundos) no **início** da mensagem `system`, antes do texto estático `MANUAL`:

```python
def system_prompt() -> str:
    now = datetime.now(BRT).isoformat()
    return f"Data e hora atual: {now}\n\n{MANUAL}"
```

Como o prefix caching exige que os primeiros tokens do prompt sejam idênticos byte a byte entre requisições, o timestamp no byte 0 invalidava o prefixo a cada chamada ao modelo.

## 4. ADR da correção

- [ADR-0003 — Estrutura de prompt para prefix caching](../adr/0003-estrutura-prompt-prefix-caching.md)

## 5. Cobertura na suíte de avaliação (`evals/run_evals.py`)

- `inc04-prompt-cache-prefixo`
