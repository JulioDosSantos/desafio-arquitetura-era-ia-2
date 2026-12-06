# 0005. Separar política de telemetria por ambiente e aplicar redação de PII no OpenTelemetry Collector

- Status: Aceito
- Data: 2026-12-06
- Nível: corporativa

## Contexto

No incidente **INC-06**, os traces exportados pela aplicação diretamente para o Jaeger continham o texto completo das perguntas, respostas e mensagens enviadas ao modelo (`app.question`, `app.answer`, `gen_ai.input.messages`) em ambiente de produção, expondo dados pessoais sensíveis (PII) como CPF e salário de colaboradores na ferramenta de observabilidade.

Ao mesmo tempo, em ambiente de desenvolvimento (`development`), engenheiros precisam inspecionar prompts e respostas para depurar qualidade e recuperação, sem que dados sensíveis como CPF e salários vazem sem redação.

## Opções consideradas

1. **Desligar tracing distribuído em produção** — evita vazamento de PII, mas elimina visibilidade de latência, cache hit rate, erros e consumo de tokens em produção.
2. **Filtrar conteúdo apenas no código da aplicação** — reduz exposição, mas não oferece defesa em profundidade caso algum atributo ou evento futuro inclua acidentalmente CPF ou salário.
3. **Aplicar política de captura controlada por `APP_ENV` na aplicação e rotear todos os traces por um `otel-collector` com processador de redação de PII (`transform/redact_pii`)** — garante zero conteúdo de prompt/resposta em `production` e defesa em profundidade com redação de CPF e salário na borda de telemetria em qualquer ambiente.

## Decisão

Adotamos a **opção 3** como padrão corporativo de observabilidade:

- **Política por ambiente na aplicação (`app/assistant/main.py` e `compose.yaml`):**
  - `APP_ENV` assume `production` por padrão (`APP_ENV: ${APP_ENV:-production}`).
  - A variável `capture_content = config.APP_ENV == "development"` restringe o registro de `app.question`, `app.answer` e `gen_ai.input.messages` exclusivamente ao ambiente `development`.
  - Em `production`, os spans (`ask`, `cache.lookup`, `hr.lookup`, `retrieval.search`, `gen_ai.chat`) exportam apenas metadados estruturados e métricas de uso (`app.tenant_id`, `app.origin`, `app.personal`, `cache.hit`, `retrieval.chunks_count`, `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`).
- **Redação centralizada no `otel-collector` (`otel/config.yaml` e `compose.yaml`):**
  - A aplicação envia traces via OTLP/HTTP para `http://otel-collector:4318` (imagem `otel/opentelemetry-collector-contrib:0.120.0`), que exporta para o Jaeger (`http://jaeger:4318`).
  - O processador `transform/redact_pii` aplica `replace_all_patterns` em atributos de `span` e `spanevent`, substituindo CPFs por `[CPF_REDIGIDO]` e salários por `[SALARIO_REDIGIDO]`.

## Consequências

- **Positivas:** elimina vazamento de conteúdo de conversa e PII em traces de produção, mantém observabilidade completa de latência/tokens/cache e protege mesmo depurações em `development` via redação centralizada no Collector.
- **Negativas:** adiciona um container (`otel-collector`) na topologia e impede inspeção direta de texto de prompt no Jaeger em produção (exigindo reprodução controlada em `development`).
- **Operacionais:** qualquer novo serviço ou atributo de telemetria deve respeitar a flag `APP_ENV` e exportar exclusivamente através do `otel-collector`.

## Evidência

- Configuração do Collector em `otel/config.yaml`, topologia em `compose.yaml` e instrumentação em `app/assistant/telemetry.py` e `app/assistant/main.py`.
- Caso automatizado na suíte de avaliação (`python -X utf8 evals/run_evals.py` e `python -X utf8 evals/gate.py`):
  - `inc06-telemetria-sem-pii-e-sem-conteudo-prod` (consulta a API do Jaeger após requisição com dados pessoais em `production` e comprova ausência de `app.question`, `app.answer`, `gen_ai.input.messages`, CPF e salário).
