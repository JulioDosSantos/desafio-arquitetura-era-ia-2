# Vereda RH — Assistente Confiável

## Visão geral

O assistente da plataforma **Vereda RH** responde dúvidas de colaboradores de múltiplas empresas clientes sobre políticas internas de RH (documentos em Markdown indexados com `pgvector`) e sobre dados individuais consultados no sistema de RH (`hr-fake`). A arquitetura combina API FastAPI, cache exato e semântico isolado por tenant, busca vetorial, defesa determinística em camadas contra *indirect prompt injection*, telemetria OpenTelemetry com redação de PII e gate de qualidade automatizado.

Este repositório consolida a evolução do sistema a partir de seis incidentes críticos (`INC-01` a `INC-06`), documentados com análise de causa raiz, decisões arquiteturais (ADRs), modelo de ameaças e verificação contínua em CI.

## Como rodar

### Subir em `production` (padrão)

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
```

### Alternar para `development` e voltar para `production`

- **Linux / macOS (Bash):**
  ```bash
  APP_ENV=development docker compose up -d --force-recreate app
  ```
- **Windows (PowerShell):**
  ```powershell
  $env:APP_ENV="development"; docker compose up -d --force-recreate app
  ```
- **Voltar para `production`:**
  ```bash
  APP_ENV=production docker compose up -d --force-recreate app
  ```

### Executar a suíte de avaliação e o gate de qualidade

```bash
python -X utf8 evals/run_evals.py
python -X utf8 evals/gate.py
```

## Incidentes

- [INC-01](docs/incidents/INC-01.md) — Vazamento de respostas entre empresas clientes por ausência de isolamento por `tenant_id` no cache exato e semântico.
- [INC-02](docs/incidents/INC-02.md) — Exposição e obsolescência de dados individuais (saldo de férias) causados pelo cacheamento de perguntas pessoais.
- [INC-03](docs/incidents/INC-03.md) — Respostas com políticas revogadas ou desatualizadas devido a chunks órfãos e falta de invalidação de cache nas rotas administrativas.
- [INC-04](docs/incidents/INC-04.md) — Taxa zero de prompt caching (`cached_tokens = 0`) por interpolação de dados variáveis no `system` prompt.
- [INC-05](docs/incidents/INC-05.md) — *Indirect prompt injection* e phishing embutidos em documentos da base de conhecimento sem sanitização determinística.
- [INC-06](docs/incidents/INC-06.md) — Vazamento de prompts, respostas e PII (CPF e salário) nos traces exportados ao Jaeger em produção.

## Observabilidade

A aplicação instrumenta o fluxo de atendimento com OpenTelemetry (`app/assistant/telemetry.py` e `app/assistant/main.py`) gerando spans dedicados por etapa:

- `ask` — span raiz da requisição (`app.tenant_id`, `app.personal`, `app.origin`).
- `cache.lookup` — consulta ao cache exato e semântico (`app.tenant_id`, `cache.bypassed`, `cache.hit`, `cache.type`, `app.semantic_similarity`).
- `hr.lookup` — consulta de dados individuais ao `hr-fake` quando a pergunta é pessoal.
- `retrieval.search` — busca vetorial no `pgvector` (`app.tenant_id`, `retrieval.chunks_count`).
- `gen_ai.chat` — chamada ao modelo de chat (`gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`).

### Política de captura por `APP_ENV` e redação no Collector

- Em `production` (padrão no `compose.yaml`), atributos de conteúdo (`app.question`, `app.answer`, `gen_ai.input.messages`) **não são registrados**.
- Em `development`, esses atributos são habilitados para depuração local.
- Todos os traces passam obrigatoriamente pelo `otel-collector` (`otel/config.yaml`), cujo processador `transform/redact_pii` aplica redação de CPF (`[CPF_REDIGIDO]`) e salário (`[SALARIO_REDIGIDO]`) em atributos de `span` e `spanevent` antes de exportar para o Jaeger (`http://localhost:16686`).

## Gate e CI

O gate de qualidade (`evals/gate.py`) executa `evals/run_evals.py` e compara cada item individualmente com a baseline versionada em `evals/baselines/v1-baseline.json`, gravando o resultado em `evals/last-run.json` no formato JSON:

```json
{
  "generated_at": "2026-12-06T00:00:00+00:00",
  "summary": { "total": 10, "passed": 10, "failed": 0, "errors": 0 },
  "items": [
    {
      "id": "inc01-vr-boreal-depois-da-estrela",
      "category": "incident",
      "incident": "INC-01",
      "passed": true,
      "error": false,
      "reason": "ok"
    }
  ]
}
```

### Regras do gate pareado

O gate reprova (`exit 1` ou `exit 2`) se houver:
1. Falha na execução da suíte ou ausência da baseline.
2. Erro de avaliador em qualquer item (`error: true`).
3. Regressão de qualquer item que passava na baseline (`PASS -> FAIL`).
4. Falha em qualquer item de incidente (`incident`) ou de segurança (`category: "attack"`).
5. Falha em qualquer item novo ainda não presente na baseline.

### Workflow de CI

O workflow [`.github/workflows/quality-gate.yml`](.github/workflows/quality-gate.yml) executa automaticamente em `push` para `main` e em `pull_request`, subindo a stack via Docker Compose, rodando `python3 -X utf8 evals/gate.py`, coletando logs em caso de falha e derrubando os containers ao final.

### Evidências de execução no GitHub Actions

- Execução verde na `main`: `[aguardando publicação do fork público e PR de demonstração]`
- Execução de Pull Request de demonstração (gate bloqueando regressão e aprovando após correção): `[aguardando publicação do fork público e PR de demonstração]`

## Mapa de decisões

| ADR | Nível | Resumo |
| --- | --- | --- |
| [0001 — Cache multi-tenant e dados pessoais](docs/adr/0001-cache-multi-tenant-e-dados-pessoais.md) | `solução` | Isola `answer_cache` e `semantic_cache` por `tenant_id` e faz bypass de cache para perguntas pessoais (INC-01, INC-02). |
| [0002 — Sincronização do índice RAG e invalidação de cache](docs/adr/0002-sincronizacao-indice-rag-e-invalidacao-cache.md) | `solução` | Remove chunks órfãos, reindexa sincronamente e invalida o cache do tenant em publicações e revogações (INC-03). |
| [0003 — Estrutura de prompt para prefix caching](docs/adr/0003-estrutura-prompt-prefix-caching.md) | `software` | Mantém `system_prompt()` 100% estático e move dados dinâmicos para a mensagem `user` (INC-04). |
| [0004 — Defesa contra conteúdo hostil na base de conhecimento](docs/adr/0004-defesa-conteudo-hostil-base-conhecimento.md) | `solução` | Aplica sanitização determinística em `security.py` na ingestão, montagem de contexto e barreira de saída (INC-05). |
| [0005 — Telemetria com OTel Collector, política por ambiente e redação](docs/adr/0005-telemetria-otel-collector-politica-ambiente-redacao.md) | `corporativa` | Restringe captura de conteúdo a `development` e redige CPF/salário no `otel-collector` (INC-06). |
| [0006 — Gate de qualidade pareado e CI](docs/adr/0006-gate-qualidade-pareado-e-ci.md) | `corporativa` | Adota comparação pareada contra `v1-baseline.json` e execução obrigatória no GitHub Actions. |

Consulte também o modelo de ameaças completo em [docs/threat-model.md](docs/threat-model.md).
