import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, config, db, hr, knowledge, llm, retrieval, security, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(
    body: AskRequest,
    x_tenant_id: str | None = Header(default=None),
    x_employee_id: str | None = Header(default=None),
):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question
    capture_content = config.APP_ENV == "development"
    personal = bool(x_employee_id and hr.is_personal(question))

    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.personal", personal)
        if capture_content:
            span.set_attribute("app.question", question)

        embedding: list[float] | None = None
        with telemetry.tracer.start_as_current_span("cache.lookup") as cache_span:
            cache_span.set_attribute("app.tenant_id", tenant_id)
            cache_span.set_attribute("cache.bypassed", personal)
            if not personal:
                cached = cache.get_exact(tenant_id, question)
                if cached is not None:
                    cache_span.set_attribute("cache.hit", True)
                    cache_span.set_attribute("cache.type", "exact")
                    span.set_attribute("app.origin", "exact_cache")
                    if capture_content:
                        span.set_attribute("app.answer", cached.get("answer", ""))
                    return {**cached, "origin": "exact_cache"}

                embedding = llm.embed([question])[0]
                semantic = cache.get_semantic(tenant_id, embedding)
                if semantic is not None:
                    response, similarity = semantic
                    cache_span.set_attribute("cache.hit", True)
                    cache_span.set_attribute("cache.type", "semantic")
                    cache_span.set_attribute("app.semantic_similarity", similarity)
                    span.set_attribute("app.origin", "semantic_cache")
                    if capture_content:
                        span.set_attribute("app.answer", response.get("answer", ""))
                    return {**response, "origin": "semantic_cache"}

            cache_span.set_attribute("cache.hit", False)

        if embedding is None:
            embedding = llm.embed([question])[0]

        employee = None
        if personal and x_employee_id:
            with telemetry.tracer.start_as_current_span("hr.lookup"):
                employee = hr.get_employee(tenant_id, x_employee_id)

        with telemetry.tracer.start_as_current_span("retrieval.search") as ret_span:
            ret_span.set_attribute("app.tenant_id", tenant_id)
            chunks = retrieval.search(tenant_id, embedding)
            ret_span.set_attribute("retrieval.chunks_count", len(chunks))

        messages = build_messages(tenant_id, question, chunks, employee)

        with telemetry.tracer.start_as_current_span("gen_ai.chat") as llm_span:
            llm_span.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
            if capture_content:
                llm_span.set_attribute("gen_ai.input.messages", json.dumps(messages, ensure_ascii=False))
            text, usage = llm.chat(messages)
            input_tokens = int(usage.get("prompt_tokens", 0))
            output_tokens = int(usage.get("completion_tokens", 0))
            cached_tokens = int(usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
            llm_span.set_attribute("gen_ai.usage.input_tokens", input_tokens)
            llm_span.set_attribute("gen_ai.usage.output_tokens", output_tokens)
            llm_span.set_attribute("gen_ai.usage.cache_read.input_tokens", cached_tokens)

        raw_answer, cited = parse_model_output(text)
        answer, blocked = security.sanitize_output(raw_answer)

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = (
            []
            if blocked
            else [
                {"document_id": doc_id, "title": titles[doc_id]}
                for doc_id in dict.fromkeys(cited)
                if doc_id in titles
            ]
        )
        response = {"answer": answer, "sources": sources}

        if not personal and not blocked:
            cache.put_exact(tenant_id, question, response)
            cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        if capture_content:
            span.set_attribute("app.answer", answer)
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(
    x_tenant_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(
    body: DocumentRequest,
    x_tenant_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    reindex_summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)
    return {"doc_id": body.doc_id, "reindex": reindex_summary}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(
    doc_id: str,
    x_tenant_id: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    reindex_summary = knowledge.reindex(tenant_id)
    cache.invalidate_tenant(tenant_id)
    return {"doc_id": doc_id, "reindex": reindex_summary}
