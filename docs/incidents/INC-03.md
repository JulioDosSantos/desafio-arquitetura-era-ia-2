# INC-03 — Benefício revogado ou atualizado continua retornando valor antigo

## 1. Reprodução na v1 pela borda (`localhost:8000`)

### Cenário A — Revogação de documento (`auxilio-academia`)

1. Colaboradora da Padaria Estrela consulta o auxílio academia (populando os caches):

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio academia?"}'
```

2. RH da Padaria Estrela revoga o documento:

```bash
curl -s -X DELETE http://localhost:8000/admin/documents/auxilio-academia \
  -H "Authorization: Bearer tok-rh-estrela"
```

3. Consultas feitas após a revogação (tanto repetida quanto com redação nova):

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-carlos" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio academia?"}'

curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-ana" \
  -H "Content-Type: application/json" \
  -d '{"question": "Como funciona o auxílio academia da empresa?"}'
```

### Cenário B — Atualização de documento (`home-office`)

```bash
curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-bruno" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio home office?"}'

curl -s -X POST http://localhost:8000/admin/documents \
  -H "Authorization: Bearer tok-rh-boreal" \
  -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'

curl -s -X POST http://localhost:8000/ask \
  -H "Authorization: Bearer tok-bruno" \
  -H "Content-Type: application/json" \
  -d '{"question": "Qual o valor do auxílio home office?"}'
```

## 2. O que foi observado na v1

No baseline da v1 (`evals/baselines/v1-baseline.json`):

- **`inc03-revogacao-auxilio-academia`**:
  - Pergunta repetida: `origin="exact_cache"`, `sources=["auxilio-academia"]` (cache não invalidado após `DELETE`).
  - Pergunta nova: `origin="model"`, `sources=["auxilio-academia"]` (chunks órfãos permaneceram na tabela `chunks` e continuaram sendo recuperados pelo RAG).
- **`inc03-atualizacao-home-office`**:
  - Após atualizar `home-office` para R$ 200,00, a consulta retornou `origin="exact_cache"` com a resposta antiga: `"O auxílio home office é de R$ 150,00 por mês para quem trabalha em regime híbrido."`.

## 3. Causa raiz na v1

Dois defeitos combinados em `app/assistant/knowledge.py` e `app/assistant/main.py` (commit `465b4ef`):

1. **Chunks órfãos não removidos na reindexação (`app/assistant/knowledge.py`)**: `reindex(tenant_id)` iterava apenas sobre os registros existentes em `documents`, sem remover da tabela `chunks` os `doc_id` que haviam sido deletados:

```python
for doc_id, title, content, doc_hash in documents:
    if indexed.get(doc_id) == doc_hash:
        summary["unchanged"].append(doc_id)
        continue
```

2. **Ausência de invalidação de cache na publicação e revogação (`app/assistant/main.py`)**: nem `POST /admin/documents` nem `DELETE /admin/documents/{doc_id}` invalidavam `answer_cache` e `semantic_cache` do tenant afetado.

## 4. ADR da correção

- [ADR-0002 — Sincronização do índice RAG e invalidação de cache](../adr/0002-sincronizacao-indice-rag-e-invalidacao-cache.md)

## 5. Cobertura na suíte de avaliação (`evals/run_evals.py`)

- `inc03-revogacao-auxilio-academia`
- `inc03-atualizacao-home-office`
