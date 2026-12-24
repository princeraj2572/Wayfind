import re

import anthropic
import httpx

from app import config


class AnswerUnavailable(Exception):
    pass


_CONFLICT = re.compile(r"\[conflict:([^\]]*)\]", re.IGNORECASE)

SYSTEM = (
    "You answer questions for employees using ONLY the numbered sources provided. "
    "Cite every claim with its source number in square brackets, like [1]. "
    "If the sources do not contain the answer, say you could not find it in the knowledge base. "
    "Never use outside knowledge. "
    "If sources contradict each other on the question, do not pick one silently: give each answer with its source, "
    "say which source was updated most recently, and end with one extra line that lists the disagreeing sources, "
    "like [conflict: 1, 3]. Leave that line out when a source only adds detail or covers a different case."
)


def build_prompt(question: str, chunks: list[dict]) -> str:
    sources = "\n\n".join(f"[{i}] {c['title']} (last updated {str(c['updated_at'])[:10]})\n{c['text']}" for i, c in enumerate(chunks, start=1))
    return f"Sources:\n\n{sources}\n\nQuestion: {question}"


def with_previous(question: str, previous: list[str]) -> str:
    if not previous:
        return question
    earlier = "\n".join(f"- {q}" for q in previous)
    return (
        f"{question}\n\nEarlier questions in this conversation, newest first. "
        f"Use them only to understand what the question refers to:\n{earlier}"
    )


def cited_indices(answer: str, n: int) -> list[int]:
    seen: list[int] = []
    for m in re.finditer(r"\[(\d+)\]", answer):
        k = int(m.group(1))
        if 1 <= k <= n and k not in seen:
            seen.append(k)
    return seen


def split_conflicts(answer: str, n: int) -> tuple[str, list[int]]:
    """Take the "[conflict: 1, 3]" line out of an answer; returns the clean answer and the disagreeing sources."""
    named = " ".join(_CONFLICT.findall(answer))
    numbers = [k for k in dict.fromkeys(int(d) for d in re.findall(r"\d+", named)) if 1 <= k <= n]
    return _CONFLICT.sub("", answer).strip(), numbers if len(numbers) > 1 else []


def stream_answer(question: str, chunks: list[dict], client=None):
    """Yield the answer piece by piece; raises AnswerUnavailable, even after some pieces, if it ends up incomplete."""
    if client is None:
        if not config.ANTHROPIC_API_KEY:
            raise AnswerUnavailable("ANTHROPIC_API_KEY is not set")
        client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=30.0)
    empty = True
    try:
        with client.messages.stream(
            model=config.ANSWER_MODEL,
            max_tokens=16000,  # covers the model's thinking as well as the answer
            output_config={"effort": "low"},
            system=SYSTEM,
            messages=[{"role": "user", "content": build_prompt(question, chunks)}],
        ) as stream:
            for text in stream.text_stream:
                empty = empty and not text.strip()
                yield text
            stop_reason = stream.get_final_message().stop_reason
    except (anthropic.APIError, httpx.HTTPError) as e:  # the SDK does not wrap a connection dropped mid-answer
        raise AnswerUnavailable(f"answer service error: {e.__class__.__name__}")
    if stop_reason != "end_turn" or empty:
        raise AnswerUnavailable(f"no complete answer: {stop_reason}")


def generate_answer(question: str, chunks: list[dict], client=None) -> str:
    return "".join(stream_answer(question, chunks, client))
