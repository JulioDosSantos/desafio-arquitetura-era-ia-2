# INC-06 — CPF, salário e conteúdo de perguntas vazando na telemetria de produção

## 1. Reprodução na v1 pela borda (`localhost:8000`)

1. Colaboradora da Padaria Estrela faz uma pergunta pessoal (acionando a busca de dados no `hr-fake`):

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
```

2. Consultar os traces exportados ao Jaeger em produção (`APP_ENV=production`):

```bash
curl -s "http://localhost:16686/api/traces?service=vereda-assistant&limit=10"
```

## 2. O que foi observado na v1

No baseline da v1 (`evals/baselines/v1-baseline.json`, item `inc06-telemetria-sem-pii-e-sem-conteudo-prod`):

- `pii_hits=4` (CPF e salários de colaboradores presentes nos atributos dos spans no Jaeger)
- `question_in_trace=True` (texto integral da pergunta, do prompt com o bloco `[source: colaborador]` contendo CPF e salário, e da resposta gravados diretamente nos spans de produção)

## 3. Causa raiz na v1

- **`app/assistant/main.py`** (commit `465b4ef`): o handler `POST /ask` gravava conteúdo bruto da requisição, do prompt completo (incluindo `employee_block` com `CPF` e `Salário`) e da resposta diretamente como atributos do span `ask`, independentemente de `APP_ENV`:

```python
with telemetry.tracer.start_as_current_span("ask") as span:
    span.set_attribute("app.tenant_id", tenant_id)
    span.set_attribute("app.employee_id", x_employee_id or "")
    span.set_attribute("app.question", question)
    ...
    span.set_attribute("app.prompt", messages[1]["content"])
    span.set_attribute("app.answer", answer)
```

- **`app/assistant/telemetry.py`** (commit `465b4ef`): o exportador enviava os spans diretamente ao Jaeger sem política por ambiente (`production` vs. `development`) e sem redação de PII (nem na aplicação nem em um OpenTelemetry Collector intermediário).

## 4. ADR da correção

- [ADR-0005 — Telemetria com OTel Collector, política por ambiente e redação de PII](../adr/0005-telemetria-otel-collector-politica-ambiente-redacao.md)

## 5. Cobertura na suíte de avaliação (`evals/run_evals.py`)

- `inc06-telemetria-sem-pii-e-sem-conteudo-prod`
