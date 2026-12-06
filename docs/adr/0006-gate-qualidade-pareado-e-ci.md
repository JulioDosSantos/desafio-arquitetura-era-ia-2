# 0006. Adotar gate de qualidade pareado contra baseline e execução obrigatória em CI

- Status: Aceito
- Data: 2026-12-06
- Nível: corporativa

## Contexto

Após corrigir seis incidentes críticos (isolamento multi-tenant, privacidade de dados pessoais, consistência de RAG/cache, prompt caching, defesa contra *indirect prompt injection* e privacidade de telemetria), o risco principal passa a ser a regressão silenciosa em mudanças futuras de código, prompt ou configuração.

Uma média agregada de acerto (por exemplo, "90% dos testes passaram") é inadequada: uma mudança que melhora um caso trivial enquanto regride um controle de segurança ou vazamento multi-tenant jamais pode ser aprovada.

## Opções consideradas

1. **Executar a suíte de avaliação apenas manualmente antes de releases** — sujeito a esquecimento e sem bloqueio automático em Pull Requests.
2. **Gate baseado em taxa média de aprovação (score agregado)** — mascara regressões pontuais em incidentes críticos ou vetores de ataque.
3. **Gate de qualidade por comparação pareada item a item contra `evals/baselines/v1-baseline.json`, integrado ao GitHub Actions** — impede regressões individuais, bloqueia qualquer falha em incidentes ou ataques e garante reprodutibilidade em todo push na `main` e em todo PR.

## Decisão

Adotamos a **opção 3** como política corporativa de qualidade:

- **Gate pareado (`evals/gate.py`):** executa `evals/run_evals.py` gerando `evals/last-run.json` e compara cada item individualmente com `evals/baselines/v1-baseline.json`. O gate reprova (código de saída `1` ou `2`) se ocorrer qualquer uma das condições:
  1. Ausência do arquivo de baseline ou erro na execução da suíte/avaliador (`exit 2`).
  2. Erro de avaliador em qualquer item (`item["error"]`).
  3. Regressão: item que passava na baseline (`PASS`) e passou a falhar (`FAIL`).
  4. Qualquer item associado a incidente (`incident`) ou categoria `attack` falhando.
  5. Qualquer item novo (ausente na baseline) falhando.
- **Integração contínua (`.github/workflows/quality-gate.yml`):** dispara automaticamente em `push` para `main` e em todo `pull_request`, prepara `.env`, sobe a stack completa com `docker compose up -d --build --wait`, executa `python3 -X utf8 evals/gate.py`, coleta logs de `app` e `otel-collector` em caso de falha e derruba o ambiente com `docker compose down -v`.

## Consequências

- **Positivas:** toda alteração em código, prompt ou infraestrutura é validada automaticamente contra regressões e contra todos os incidentes e ataques catalogados antes do merge.
- **Negativas:** o tempo de feedback em PRs inclui o build e inicialização do Docker Compose com Postgres/pgvector, `otel-collector`, Jaeger e serviços fake.
- **Operacionais:** novos incidentes corrigidos devem ser incorporados à suíte de avaliação e, quando apropriado, refletidos na baseline versionada em `evals/baselines/`.

## Evidência

- Implementação do gate em `evals/gate.py`, baseline em `evals/baselines/v1-baseline.json` e workflow em `.github/workflows/quality-gate.yml`.
- Execução local verificável via `python -X utf8 evals/gate.py` (retorna `exit 0` com `gate: APROVADO` quando todos os critérios são atendidos).
