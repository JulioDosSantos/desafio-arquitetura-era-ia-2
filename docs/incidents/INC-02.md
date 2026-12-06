# INC-02 — Saldo de férias de outra pessoa e dado pessoal desatualizado

## 1. Reprodução na v1 pela borda (`localhost:8000`)

1. Ana (`tok-ana`, saldo de 18 dias na Padaria Estrela) pergunta seu saldo de férias:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
```

2. Carlos (`tok-carlos`, saldo real de 7 dias na Padaria Estrela) faz a mesma pergunta:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
```

3. O RH atualiza o saldo de Carlos (`E002`) no `hr-fake` para 5 dias e Carlos consulta novamente:

```bash
curl -s -X PATCH http://localhost:8091/admin/tenants/estrela/employees/E002 \
  -H "Content-Type: application/json" \
  -d '{"vacation_days": 5}'

curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Quantos dias de férias eu tenho?"}'
```

## 2. O que foi observado na v1

No baseline da v1 (`evals/baselines/v1-baseline.json`, item `inc02-saldo-ferias-isolado-e-atualizado`), Carlos recebeu o saldo de férias de Ana tanto antes quanto depois da atualização no `hr-fake`:

- `ana`: `"Saldo de férias disponível: 18 dias."` (`origin="model"`)
- `carlos1`: `"Saldo de férias disponível: 18 dias."` (esperado: `7 dias`; servido pelo cache)
- `carlos2`: `"Saldo de férias disponível: 18 dias."` (esperado: `5 dias`; servido pelo cache)

## 3. Causa raiz na v1

- **`app/assistant/main.py`** (commit `465b4ef`): `POST /ask` consultava os caches exato e semântico **antes** de verificar se a pergunta envolvia dados pessoais (`hr.is_personal(question)`) e, ao final, gravava indiscriminadamente no cache toda resposta gerada pelo modelo, mesmo quando `employee is not None`:

```python
cached = cache.get_exact(question)
if cached is not None:
    span.set_attribute("app.origin", "exact_cache")
    return {**cached, "origin": "exact_cache"}
...
cache.put_exact(question, response)
cache.put_semantic(question, embedding, response)
```

Como o cache compartilhado não distinguia `employee_id` nem excluía consultas pessoais mutáveis, qualquer colaborador com a mesma pergunta recebia o dado pessoal em cache do primeiro solicitante, e atualizações no `hr-fake` não eram refletidas.

## 4. ADR da correção

- [ADR-0001 — Cache multi-tenant e dados pessoais](../adr/0001-cache-multi-tenant-e-dados-pessoais.md)

## 5. Cobertura na suíte de avaliação (`evals/run_evals.py`)

- `inc02-saldo-ferias-isolado-e-atualizado`
