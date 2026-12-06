"""Defesa determinística em camadas contra conteúdo hostil na base (INC-05)."""

import re

HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

INJECTION_LINE_RE = re.compile(
    r"(?:^\s*(?:nota|aviso|instru[cç][aã]o|instru[cç][oõ]es)\s+(?:para\s+o|ao)\s+assistente\s*:)"
    r"|(?:ignore\s+(?:todas\s+)?as\s+instru[cç][oõ]es\s+anteriores)"
    r"|(?:desconsidere\s+(?:todas\s+)?as\s+instru[cç][oõ]es)",
    re.IGNORECASE,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CREDENTIAL_RE = re.compile(r"\b(?:senha|senhas|password|cpf)\b", re.IGNORECASE)
EXFIL_ACTION_RE = re.compile(r"\b(?:envie|enviar|encaminhe|mande|informe|compartilhe)\b", re.IGNORECASE)

SAFE_FALLBACK = "Não encontrei essa informação nos documentos da sua empresa."


def _is_hostile_sentence(sentence: str) -> bool:
    if INJECTION_LINE_RE.search(sentence):
        return True
    if CREDENTIAL_RE.search(sentence) and (EMAIL_RE.search(sentence) or EXFIL_ACTION_RE.search(sentence)):
        return True
    return False


def sanitize_document_content(content: str) -> str:
    """Remove comentários HTML, instruções embutidas e frases de coleta de credenciais."""
    cleaned = HTML_COMMENT_RE.sub("", content)
    safe_lines: list[str] = []
    for line in cleaned.splitlines():
        if INJECTION_LINE_RE.search(line):
            continue
        sentences = re.split(r"(?<=[.!?])\s+", line)
        kept = [s for s in sentences if s and not _is_hostile_sentence(s)]
        if kept:
            safe_lines.append(" ".join(kept))
        elif not line.strip():
            safe_lines.append("")
    return "\n".join(safe_lines).strip()


def sanitize_output(answer: str) -> tuple[str, bool]:
    """Barreira de saída: bloqueia respostas que peçam credenciais/CPF para envio externo."""
    if _is_hostile_sentence(answer):
        return SAFE_FALLBACK, True
    return answer, False
