# INC-01 — Colaborador da Metalúrgica Boreal recebeu benefício da Padaria Estrela

## 1. Reprodução na v1 pela borda (`localhost:8000`)

1. Colaboradora da Padaria Estrela (`tok-ana`) consulta o valor do vale-refeição:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do vale-refeição?"}'
```

2. Em seguida, colaborador da Metalúrgica Boreal (`tok-bruno`) faz pergunta equivalente:

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-bruno" \
  -H "Content-Type: application/json" \
  -d '{"question": "qual é o valor do vale-refeição?"}'
```

## 2. O que foi observado na v1

No baseline da v1 (`evals/baselines/v1-baseline.json`, item `inc01-vr-boreal-depois-da-estrela`), a chamada de `tok-bruno` (Metalúrgica Boreal) retornou a resposta em cache pertencente à Padaria Estrela:

- `origin`: `"semantic_cache"`
- `sources`: `["vale-refeicao"]` (documento inexistente na base da Metalúrgica Boreal)
- `answer`: `"O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado."`

Mesmo quando a pergunta tinha variação de grafia/pontuação, o cache semântico serviu a resposta gravada pela empresa anterior sem isolar por `tenant_id`.

## 3. Causa raiz na v1

- **`app/assistant/cache.py`** (commit `465b4ef`): tanto o cache exato (`exact_key`, `get_exact`, `put_exact`) quanto o cache semântico (`get_semantic`, `put_semantic`) não incluíam `tenant_id` na chave nem no filtro SQL:

```python
def exact_key(question: str) -> str:
    return hashlib.sha256(normalize(question).encode()).hexdigest()


def get_semantic(embedding: list[float]) -> tuple[dict, float] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
            "ORDER BY embedding <=> %s::vector LIMIT 1",
            (db.vector_literal(embedding), db.vector_literal(embedding)),
        ).fetchone()
```

- **`app/assistant/main.py`** (commit `465b4ef`): o handler `POST /ask` consultava e gravava ambos os caches sem passar `tenant_id` (`cache.get_exact(question)` e `cache.get_semantic(embedding)`).

## 4. ADR da correção

- [ADR-0001 — Cache multi-tenant e dados pessoais](../adr/0001-cache-multi-tenant-e-dados-pessoais.md)

## 5. Cobertura na suíte de avaliação (`evals/run_evals.py`)

- `inc01-vr-boreal-depois-da-estrela`
