from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Literal


ROUTING_VERSION = "query-router-v1.3"
GRAPH_QUERY_VERSION = "knowledge-graph-query-v1.3"

GESIL_KEY = "gesil sampaio amarante segundo"
GESIL_ALIASES = (
    GESIL_KEY,
    "dr gesil sampaio amarante segundo",
    "gesil samapaio amarante segundo",
    "gesil amarante sampaio segundo",
)
GESIL_LABEL = "Gesil Sampaio Amarante Segundo"

Route = Literal["semantic", "structural", "hybrid"]


@dataclass(frozen=True)
class QueryPlan:
    route: Route
    intent: str
    explanation: str
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphQueryResult:
    query_identifier: str
    sql_text: str
    rows: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    answer_text: str
    duration_ms: float


def normalize_question(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text).split())


def _edition_number(normalized: str) -> int | None:
    match = re.search(r"\bedic(?:ao|oes)\s+(?:numero\s+)?([1-5])\b", normalized)
    return int(match.group(1)) if match else None


def _name_after(normalized: str, marker: str) -> str | None:
    match = re.search(marker + r"\s+([a-z][a-z ]{2,80})", normalized)
    if not match:
        return None
    value = re.split(
        r"\b(?:que|sobre|na|no|nas|nos|em|entre|por edicao)\b",
        match.group(1),
        maxsplit=1,
    )[0]
    return " ".join(value.split()) or None


def classify_question(question: str) -> QueryPlan:
    normalized = normalize_question(question)
    edition = _edition_number(normalized)
    has_content_cue = any(
        cue in normalized
        for cue in (
            " sobre ", " tema ", " tratam ", " aborda", " investig", " aplicac",
            " contribuic", " metodologia", " problema", " resultado", " biodiversidade",
            " cacau", " saude", " ambiental", " inteligencia artificial",
        )
    )
    has_count_cue = any(
        cue in normalized
        for cue in (
            "quantos", "quantas", "quantidade", "total", "maior numero",
            "mais trabalhos", "mais pdf", "ranking", "distribuicao",
        )
    )

    advisor_name = _name_after(
        normalized,
        r"(?:(?:orientados?|orientadas?)\s+(?:por|pelo|pela)(?:\s+(?:professor|professora|orientador|orientadora))?|(?:do|da)\s+orientador(?:a)?|orientador(?:a)?)",
    )
    author_name = _name_after(
        normalized,
        r"(?:(?:apresentados?|apresentadas?|escritos?|escritas?|produzidos?|produzidas?)\s+(?:por|pelo|pela)(?:\s+(?:aluno|aluna|autor|autora|participante))?|(?:do|da)\s+autor(?:a)?(?:\s+principal)?|autor(?:a)?(?:\s+principal)?|participante\s+principal)",
    )
    course_name = _name_after(normalized, r"\bcurso(?:\s+de)?")

    if "orientador" in normalized and any(
        cue in normalized for cue in ("mais trabalhos", "mais pdf", "maior numero", "ranking")
    ):
        if has_content_cue:
            return QueryPlan(
                "hybrid",
                "semantic_with_structural_context",
                "A pergunta combina um tema textual com uma agregação por orientador.",
                {"edition": edition} if edition else {},
            )
        return QueryPlan(
            "structural",
            "top_advisors",
            "A pergunta solicita um ranking ou máximo calculado sobre relações de orientação.",
        )

    if advisor_name:
        if has_content_cue:
            return QueryPlan(
                "hybrid",
                "semantic_by_advisor",
                "A pergunta exige filtrar pelo orientador e depois recuperar conteúdo textual.",
                {"advisor_name": advisor_name, **({"edition": edition} if edition else {})},
            )
        return QueryPlan(
            "structural",
            "works_by_advisor",
            "A pergunta solicita trabalhos ligados explicitamente a um orientador.",
            {"advisor_name": advisor_name, **({"edition": edition} if edition else {})},
        )

    if author_name:
        if has_content_cue:
            return QueryPlan(
                "hybrid",
                "semantic_by_author",
                "A pergunta exige filtrar pelo autor principal e recuperar conteúdo textual.",
                {"author_name": author_name, **({"edition": edition} if edition else {})},
            )
        return QueryPlan(
            "structural",
            "works_by_author",
            "A pergunta solicita os trabalhos ligados explicitamente ao autor principal.",
            {"author_name": author_name, **({"edition": edition} if edition else {})},
        )

    if "curso" in normalized and any(
        cue in normalized for cue in ("mais trabalhos", "maior numero", "ranking")
    ):
        return QueryPlan(
            "structural",
            "top_courses",
            "A pergunta solicita um ranking de cursos por quantidade de trabalhos.",
        )

    if edition is None and has_count_cue and any(
        term in normalized for term in ("edicao", "edicoes")
    ):
        return QueryPlan(
            "structural",
            "works_per_edition",
            "A pergunta solicita uma distribuição ou comparação integral entre as edições.",
        )

    if edition is not None and not course_name and (
        has_count_cue or ("trabalho" in normalized and not has_content_cue)
    ):
        return QueryPlan(
            "structural",
            "works_by_edition",
            "A pergunta solicita os trabalhos registrados em uma edição.",
            {"edition": edition},
        )

    if edition is not None and has_content_cue and not course_name:
        return QueryPlan(
            "hybrid",
            "semantic_by_edition",
            "A pergunta restringe a busca semântica a uma edição do grafo.",
            {"edition": edition},
        )

    if course_name:
        if has_content_cue:
            return QueryPlan(
                "hybrid",
                "semantic_by_course",
                "A pergunta exige filtrar pelo curso e recuperar conteúdo textual.",
                {"course_name": course_name, **({"edition": edition} if edition else {})},
            )
        return QueryPlan(
            "structural",
            "works_by_course",
            "A pergunta solicita trabalhos vinculados explicitamente a um curso.",
            {"course_name": course_name, **({"edition": edition} if edition else {})},
        )

    if has_count_cue and any(term in normalized for term in ("anais", "corpus", "base")):
        return QueryPlan(
            "structural",
            "corpus_summary",
            "A pergunta solicita estatísticas globais armazenadas no banco.",
        )

    return QueryPlan(
        "semantic",
        "semantic_content",
        "A pergunta solicita evidências presentes no conteúdo textual dos trabalhos.",
    )


CORPUS_SUMMARY_SQL = """SELECT
    (SELECT count(*) FROM documents) AS documents,
    (SELECT count(*) FROM knowledge_graph_entities) AS entities,
    (SELECT count(*) FROM knowledge_graph_relations) AS relations,
    (SELECT count(*) FROM knowledge_graph_entities WHERE entity_type = 'person') AS people,
    (SELECT count(*) FROM knowledge_graph_entities WHERE entity_type = 'course') AS courses"""

ENTITY_SOURCES_SQL = """SELECT DISTINCT
       d.sha256 AS document_sha256,
       d.edition,
       d.participant_name,
       w.label AS document_title
FROM knowledge_graph_relations r
JOIN documents d ON d.sha256 = r.source_document_sha256
JOIN knowledge_graph_entities w ON w.entity_id = r.source_entity_id
WHERE r.relation_type = %(relation_type)s
  AND r.target_entity_id = %(entity_id)s
ORDER BY d.edition, d.participant_name, d.sha256
"""

EDITION_SOURCES_SQL = """SELECT DISTINCT
       d.sha256 AS document_sha256,
       d.edition,
       d.participant_name,
       w.label AS document_title
FROM knowledge_graph_relations r
JOIN documents d ON d.sha256 = r.source_document_sha256
JOIN knowledge_graph_entities w ON w.entity_id = r.source_entity_id
WHERE r.relation_type = 'PRESENTED_IN'
  AND r.target_entity_id = %(entity_id)s
ORDER BY d.participant_name, d.sha256
"""


ENTITY_LOOKUP = {
    "works_by_advisor": ("ADVISED_BY", "advisor_name", "Orientação"),
    "works_by_author": ("AUTHORED_BY", "author_name", "Participante principal"),
    "works_by_course": ("ASSOCIATED_WITH_COURSE", "course_name", "Curso"),
}

ENTITY_KEY = """CASE WHEN p.entity_type = 'person' AND p.canonical_key = ANY(%(aliases)s)
    THEN %(official_name)s ELSE p.canonical_key END"""
ENTITY_LABEL = """CASE WHEN p.entity_type = 'person' AND p.canonical_key = ANY(%(aliases)s)
    THEN %(official_label)s ELSE p.label END"""

MATCHED_WORKS_SQL = f"""SELECT DISTINCT
    {ENTITY_KEY} AS entity_key, {ENTITY_LABEL} AS label,
    d.sha256 AS document_sha256, d.edition, d.participant_name, w.label AS document_title
FROM knowledge_graph_relations r
JOIN knowledge_graph_entities p ON p.entity_id = r.target_entity_id
JOIN knowledge_graph_entities w ON w.entity_id = r.source_entity_id
JOIN documents d ON d.sha256 = r.source_document_sha256
WHERE r.relation_type = %(relation)s AND {ENTITY_KEY} LIKE %(pattern)s
    AND (%(edition)s::smallint IS NULL OR d.edition = %(edition)s)
ORDER BY d.edition, d.participant_name, d.sha256, entity_key, label"""


def _serialize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _matched_works(conn: Any, relation: str, name: str = "", edition: int | None = None) -> list[dict[str, Any]]:
    key = normalize_question(name)
    if key in GESIL_ALIASES:
        key = GESIL_KEY
    params = {
        "relation": relation, "pattern": f"%{key}%", "edition": edition,
        "aliases": list(GESIL_ALIASES), "official_name": GESIL_KEY, "official_label": GESIL_LABEL,
    }
    return _serialize_rows(conn.execute(MATCHED_WORKS_SQL, params).fetchall())


def _unique_works(works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return list({work["document_sha256"]: work for work in works}.values())


def _summaries(works: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for work in works:
        groups.setdefault(work["entity_key"], []).append(work)
    results = []
    for group in groups.values():
        editions: dict[int, int] = {}
        for work in _unique_works(group):
            number = int(work["edition"])
            editions[number] = editions.get(number, 0) + 1
        results.append({
            "label": group[0]["label"], "role": role,
            "work_count": sum(editions.values()), "editions": editions,
        })
    return sorted(results, key=lambda row: (-row["work_count"], row["label"]))


def execute_structural_query(conn: Any, plan: QueryPlan) -> GraphQueryResult:
    if plan.route != "structural":
        raise ValueError("O plano informado não é estrutural")
    started = time.perf_counter()
    sources: list[dict[str, Any]] = []
    sql_text = MATCHED_WORKS_SQL
    edition = plan.parameters.get("edition")
    query_identifier = f"graph.{plan.intent}.v3"

    if plan.intent in ("top_advisors", "top_courses"):
        advisors = plan.intent == "top_advisors"
        relation, role = ("ADVISED_BY", "Orientação") if advisors else ("ASSOCIATED_WITH_COURSE", "Curso")
        works = _matched_works(conn, relation)
        sources = _unique_works(works)
        serialized = _summaries(works, role)
        heading = "Orientadores" if advisors else "Cursos"
        ranking = "\n".join(
            f"{position}. {row['label']} ({row['work_count']} trabalhos)"
            for position, row in enumerate(serialized, start=1)
        )
        answer = f"{heading} por quantidade de trabalhos no corpus:\n{ranking}" if ranking else (
            "Nenhum vínculo encontrado no grafo."
        )

    elif plan.intent in ("works_by_edition", "works_per_edition"):
        sources = _unique_works(_matched_works(conn, "PRESENTED_IN", edition=edition))
        serialized = _summaries(sources, "Edição")
        for row in serialized:
            row["edition"] = str(next(iter(row["editions"])))
        serialized.sort(key=lambda row: int(row["edition"]))
        distribution = "; ".join(f"{row['label']}: {row['work_count']}" for row in serialized)
        answer = f"{len(sources)} trabalhos distintos no grafo. Por edição: {distribution}." if sources else (
            "Nenhum trabalho encontrado para as edições consultadas."
        )

    elif plan.intent in ENTITY_LOOKUP:
        relation, parameter, role = ENTITY_LOOKUP[plan.intent]
        name = str(plan.parameters[parameter])
        works = _matched_works(conn, relation, name, edition)
        prefix = ""
        if not works and relation == "AUTHORED_BY":
            prefix = "Nenhum trabalho encontrado com o nome informado como participante principal."
            works = _matched_works(conn, "ADVISED_BY", name, edition)
            role = "Orientação"
        sources = _unique_works(works)
        serialized = _summaries(works, role)
        lines = []
        for row in serialized:
            distribution = "; ".join(f"edição {n}: {count}" for n, count in row["editions"].items())
            lines.append(f"{row['role']} • {row['label']}: {row['work_count']} trabalhos ({distribution}).")
        if sources:
            answer = "\n".join(filter(None, [
                prefix, f"{len(sources)} trabalhos distintos encontrados. Todos os títulos e PDFs estão na lista de fontes.",
                *lines,
            ]))
        else:
            answer = prefix or f"Nenhum trabalho encontrado para o vínculo de {role.lower()} informado."

    elif plan.intent == "corpus_summary":
        sql_text = CORPUS_SUMMARY_SQL
        row = conn.execute(sql_text).fetchone()
        serialized = _serialize_rows([row])
        answer = (
            f"O corpus possui {row['documents']} documentos. A projeção contém "
            f"{row['entities']} entidades e {row['relations']} relações, incluindo "
            f"{row['people']} pessoas e {row['courses']} cursos."
        )
        query_identifier = "graph.corpus_summary.v1"

    else:
        raise ValueError(f"Intenção estrutural não suportada: {plan.intent}")

    duration_ms = (time.perf_counter() - started) * 1000
    return GraphQueryResult(
        query_identifier=query_identifier,
        sql_text=sql_text.strip(),
        rows=serialized,
        sources=sources,
        answer_text=answer,
        duration_ms=duration_ms,
    )


def resolve_hybrid_scope(conn: Any, plan: QueryPlan) -> list[str] | None:
    if plan.route != "hybrid":
        return None
    if plan.intent == "semantic_by_edition":
        rows = conn.execute(
            """SELECT DISTINCT r.source_document_sha256 AS document_sha256
               FROM knowledge_graph_relations r
               JOIN knowledge_graph_entities e ON e.entity_id = r.target_entity_id
               WHERE r.relation_type = 'PRESENTED_IN'
                 AND e.canonical_key = %s""",
            (str(plan.parameters["edition"]),),
        ).fetchall()
        return [str(row["document_sha256"]).strip() for row in rows]
    lookup = ENTITY_LOOKUP.get(plan.intent.replace("semantic_", "works_", 1))
    if lookup:
        relation, parameter, _ = lookup
        works = _matched_works(conn, relation, str(plan.parameters[parameter]), plan.parameters.get("edition"))
        return [str(work["document_sha256"]).strip() for work in _unique_works(works)]
    return None
