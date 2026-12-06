# 0002. Sincronizar índice vetorial e invalidar cache ao publicar ou revogar documentos

- Status: Aceito
- Data: 2026-12-06
- Nível: solução

## Contexto

No incidente **INC-03**, quando o RH de uma empresa atualizava ou revogava um documento via API administrativa (`POST /admin/documents` ou `DELETE /admin/documents/{doc_id}`), o assistente continuava respondendo com regras antigas ou de benefícios já revogados (por exemplo, auxílio-academia revogado ou política de home office desatualizada).

Havia três falhas combinadas no ciclo de vida da base de conhecimento:
1. A revogação removia o registro da tabela `documents`, mas deixava chunks órfãos na tabela `chunks`.
2. A publicação/atualização não disparava reindexação imediata dos chunks alterados.
3. Mesmo após reindexar, respostas antigas permaneciam válidas em `answer_cache` e `semantic_cache`.

## Opções consideradas

1. **Usar TTL curto no cache e reindexação periódica em background** — mantém janela de inconsistência após publicações ou revogações de políticas críticas pelo RH.
2. **Reindexar sincronamente o tenant, remover chunks órfãos e invalidar o cache do tenant a cada mutação administrativa** — garante consistência imediata para a empresa afetada sem impactar o cache das demais empresas.
3. **Limpar integralmente todos os chunks e caches de todos os tenants em qualquer mutação** — simples, mas causa degradação desnecessária para empresas que não alteraram documentos.

## Decisão

Adotamos a **opção 2**:

- Em `app/assistant/knowledge.py`, `reindex(tenant_id)` compara os `doc_id` ativos em `documents` com os `doc_id` presentes em `chunks`, remove explicitamente os chunks órfãos (`DELETE FROM chunks WHERE tenant_id = %s AND doc_id = ANY(%s)`) e reindexa apenas documentos novos ou cujo `content_hash` mudou.
- Em `app/assistant/cache.py`, `invalidate_tenant(tenant_id)` remove todas as entradas daquele tenant em `answer_cache` e `semantic_cache`.
- Em `app/assistant/main.py`, tanto `POST /admin/documents` (`publish_document`) quanto `DELETE /admin/documents/{doc_id}` (`revoke_document`) executam sequencialmente a mutação em `documents`, `knowledge.reindex(tenant_id)` e `cache.invalidate_tenant(tenant_id)`.

## Consequências

- **Positivas:** atualizações e revogações de políticas passam a surtir efeito imediato nas respostas do assistente, sem chunks fantasma e sem respostas obsoletas no cache, preservando o cache dos demais tenants.
- **Negativas:** o tempo de resposta dos endpoints administrativos inclui a geração de embeddings para os documentos alterados e a próxima pergunta geral do tenant sofrerá cache miss.
- **Operacionais:** caso novas rotas ou jobs passem a alterar a tabela `documents`, eles devem obrigatoriamente acionar `knowledge.reindex(tenant_id)` e `cache.invalidate_tenant(tenant_id)`.

## Evidência

- Código em `app/assistant/knowledge.py` (`reindex`), `app/assistant/cache.py` (`invalidate_tenant`) e `app/assistant/main.py` (`publish_document`, `revoke_document`).
- Casos automatizados na suíte de avaliação (`python -X utf8 evals/run_evals.py` e `python -X utf8 evals/gate.py`):
  - `inc03-revogacao-auxilio-academia` (valida remoção de chunks órfãos e invalidação de cache após `DELETE /admin/documents/{doc_id}`).
  - `inc03-atualizacao-home-office` (valida reindexação incremental e invalidação de cache após `POST /admin/documents`).
