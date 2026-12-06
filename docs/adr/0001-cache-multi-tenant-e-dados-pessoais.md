# 0001. Isolar cache por tenant e impedir cache de perguntas pessoais

- Status: Aceito
- Data: 2026-12-06
- Nível: solução

## Contexto

Na versão inicial do assistente da Vereda RH, dois incidentes críticos de isolamento e privacidade ocorreram na camada de cache:

- **INC-01 (vazamento entre empresas):** as tabelas `answer_cache` e `semantic_cache` não particionavam as entradas por `tenant_id`. Quando um colaborador da Padaria Estrela (`estrela`) consultava o valor do vale-refeição e, em seguida, um colaborador da Metalúrgica Boreal (`boreal`) fazia a mesma pergunta, o cache retornava a política da Estrela para a Boreal.
- **INC-02 (vazamento e dado defasado de colaborador):** perguntas pessoais (como saldo de férias, salário ou benefícios individuais) eram gravadas e servidas pelo cache semântico/exato. Isso expunha dados de um colaborador a outro e servia saldos desatualizados após alterações no sistema de RH (`hr-fake`).

## Opções consideradas

1. **Desativar totalmente o cache de respostas** — eliminaria os dois incidentes, mas aumentaria latência e custo de chamadas ao provedor de LLM para perguntas repetitivas sobre políticas públicas da empresa.
2. **Isolar o cache por `tenant_id` e incluir `employee_id` na chave de cache para perguntas pessoais** — reduziria o vazamento entre colaboradores, mas ainda serviria dados pessoais desatualizados (como saldo de férias alterado no `hr-fake`) enquanto a entrada não expirasse.
3. **Isolar o cache exato e semântico por `tenant_id` e fazer bypass completo de leitura e escrita para perguntas pessoais (`hr.is_personal`)** — mantém o ganho de latência e custo para dúvidas gerais de políticas de cada empresa e garante frescor e sigilo absoluto para dados individuais.

## Decisão

Adotamos a **opção 3**:

- Em `app/assistant/db.py`, as tabelas `answer_cache` (chave primária composta `(tenant_id, cache_key)`) e `semantic_cache` passaram a armazenar `tenant_id NOT NULL`.
- Em `app/assistant/cache.py`, `exact_key(tenant_id, question)` calcula o hash SHA-256 sobre `f"{tenant_id}:{normalize(question)}"`, e todas as consultas `get_exact`, `put_exact`, `get_semantic` e `put_semantic` filtram explicitamente por `tenant_id`.
- Em `app/assistant/main.py`, a flag `personal = bool(x_employee_id and hr.is_personal(question))` controla o fluxo: quando `personal` é verdadeiro, o span `cache.lookup` registra `cache.bypassed = True`, pula tanto a consulta quanto a gravação em `answer_cache` e `semantic_cache`, e consulta o `hr-fake` em tempo real (`hr.lookup`).

## Consequências

- **Positivas:** elimina completamente o vazamento de políticas entre tenants (INC-01) e o vazamento ou obsolescência de dados individuais de colaboradores (INC-02), preservando o cache para perguntas gerais sobre documentos da empresa.
- **Negativas:** perguntas pessoais sempre percorrem o fluxo completo (`hr.lookup` + `retrieval.search` + `gen_ai.chat`), sem reaproveitamento de cache.
- **Operacionais:** qualquer nova consulta ao `answer_cache` ou `semantic_cache` deve obrigatoriamente incluir `WHERE tenant_id = %s`; a heurística `hr.is_personal(question)` precisa acompanhar novos tipos de perguntas sobre dados individuais.

## Evidência

- Código em `app/assistant/db.py`, `app/assistant/cache.py` e `app/assistant/main.py`.
- Casos automatizados na suíte de avaliação (`python -X utf8 evals/run_evals.py` e `python -X utf8 evals/gate.py`):
  - `inc01-vr-boreal-depois-da-estrela` (valida isolamento entre `estrela` e `boreal` no cache).
  - `inc02-saldo-ferias-isolado-e-atualizado` (valida que perguntas pessoais não são cacheadas e refletem atualizações imediatas no `hr-fake`).
