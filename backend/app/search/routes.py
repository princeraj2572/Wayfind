import json
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.auth import members
from app.auth.deps import current_user
from app.db import connect, get_conn
from app.search.answer import AnswerUnavailable, cited_indices, generate_answer, split_conflicts, stream_answer, with_previous
from app.search.service import search

router = APIRouter()

NO_MATCH = "no matching documents found"  # the web app checks for this text


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    space_ids: list[int] | None = None
    previous_questions: list[Annotated[str, Field(max_length=2000)]] = Field(default=[], max_length=2)  # newest first

    @field_validator("question", mode="after")
    @classmethod
    def _strip_nul(cls, v: str) -> str:
        return v.replace("\x00", "")

    @field_validator("previous_questions", mode="after")
    @classmethod
    def _strip_nul_previous(cls, v: list[str]) -> list[str]:
        return [q.replace("\x00", "") for q in v]


def _start(body: AskIn, user, conn):
    """Search, and log the question right away so it is kept even if the reader leaves before the answer."""
    mine = [s["id"] for s in members.list_my_spaces(conn, user["id"])]
    allowed = set(mine)
    space_ids = mine if body.space_ids is None else [i for i in body.space_ids if i in allowed]

    # the new question goes first: the search models only read the start of a long text
    hits = search(conn, " ".join([body.question, *body.previous_questions]), space_ids, mode="hybrid", top_k=5)
    sources = [
        {
            "n": i,
            "chunk_id": h["id"],
            "document_id": h["document_id"],
            "title": h["title"],
            "text": h["text"],
            "updated_at": h["updated_at"].isoformat(),
        }
        for i, h in enumerate(hits, start=1)
    ]
    query_id = conn.execute(
        "INSERT INTO queries (user_id, text, space_ids, result_count) VALUES (%s, %s, %s, %s) RETURNING id",
        (user["id"], body.question, space_ids, len(hits)),
    ).fetchone()["id"]
    return query_id, hits, sources


def _finish(conn, query_id, sources, answer, error):
    conflicts = []
    if answer is not None:
        answer, conflicts = split_conflicts(answer, len(sources))
    cited_numbers = cited_indices(answer or "", len(sources))
    cited = [sources[k - 1]["chunk_id"] for k in cited_numbers]
    cited_documents = sorted({sources[k - 1]["document_id"] for k in cited_numbers})
    conn.execute(
        "UPDATE queries SET cited_chunk_ids = %s, cited_document_ids = %s, answer_generated = %s WHERE id = %s",
        (cited, cited_documents, answer is not None, query_id),
    )
    return {"answer": answer, "answer_error": error, "sources": sources, "conflicts": conflicts}


@router.post("/ask")
def ask(body: AskIn, user=Depends(current_user), conn=Depends(get_conn)):
    query_id, hits, sources = _start(body, user, conn)
    answer, error = None, None
    if not hits:
        error = NO_MATCH
    else:
        try:
            answer = generate_answer(with_previous(body.question, body.previous_questions), hits)
        except AnswerUnavailable as e:
            error = str(e)
    return _finish(conn, query_id, sources, answer, error)


@router.post("/ask/stream")
def ask_stream(body: AskIn, user=Depends(current_user), conn=Depends(get_conn)):
    """Same as /ask, sent as one JSON object per line: the sources, pieces of text, then the /ask response."""
    query_id, hits, sources = _start(body, user, conn)

    def events():
        yield _line("sources", sources=sources)
        pieces, error = [], None
        if not hits:
            error = NO_MATCH
        else:
            try:
                for piece in stream_answer(with_previous(body.question, body.previous_questions), hits):
                    pieces.append(piece)
                    yield _line("text", text=piece)
            except AnswerUnavailable as e:
                error = str(e)
        with connect() as own:  # FastAPI may already have closed the request's connection
            result = _finish(own, query_id, sources, None if error else "".join(pieces), error)
        yield _line("done", **result)

    return StreamingResponse(events(), media_type="application/x-ndjson")


def _line(kind: str, **data) -> str:
    return json.dumps({"type": kind, **data}) + "\n"
