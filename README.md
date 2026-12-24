# Wayfind

An internal knowledge base with AI search. Employees write or upload documents, then ask
questions in plain language and get a direct answer with citations to the source documents.

Search is hybrid: pgvector similarity (sentence-transformers) and PostgreSQL full-text search,
merged with Reciprocal Rank Fusion. A second small model then reranks the best ten passages, and
Claude answers from the top five. A question unrelated to every document gets "no matching
documents" and is not sent to Claude.

Status: the backend API and the web app (sign in, spaces, ask, documents, the markdown editor, members management and admin-only analytics) are complete.

## Features

- Accounts with open signup; JWT bearer tokens (argon2 password hashes)
- Spaces with per-space roles: viewer (search/read), editor (write documents), admin (manage members)
- Documents in markdown, plus upload of `.md`, `.txt`, `.pdf` and `.docx`
- Background chunking and embedding on every save
- `POST /ask`: hybrid search over only the spaces the caller belongs to, answer with `[n]` citations
- Follow-up questions such as "and in London?": the last two questions of the chat are searched along with the new one
- Answers appear in the web app while they are being written
- Warnings when sources disagree, or when a cited source was last updated over a year ago
- If the Claude API is unavailable, `/ask` still returns the ranked source chunks

## Requirements

- Python 3.11+
- Docker (for PostgreSQL with the pgvector extension)
- Node.js 22 (for the web app)

## Setup

From the repository root:

```
docker compose up -d
docker compose exec db createdb -U wayfind wayfind_test

cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

The database container listens on host port **5433** (not 5432) so it does not clash with a
local PostgreSQL install. The first search or test run downloads the embedding and
reranking models (about 90 MB each).

## Configuration

Environment variables:

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `JWT_SECRET` | yes | none | Signs login tokens. Use a long random value (64+ characters). The app refuses to start without it. |
| `DATABASE_URL` | no | `postgresql://wayfind:wayfind@localhost:5433/wayfind` | Database connection |
| `JWT_EXPIRE_MINUTES` | no | `60` | Token lifetime |
| `ANTHROPIC_API_KEY` | for answers | none | Enables Claude answers; without it `/ask` returns sources only |
| `ANSWER_MODEL` | no | `claude-sonnet-5` | Model used for answers |

## Run

From `backend`, with the virtual environment active:

```
set JWT_SECRET=<a long random string>         # PowerShell: $env:JWT_SECRET="..."
set ANTHROPIC_API_KEY=<your key>
uvicorn app.main:app --reload
```

Interactive API docs are at http://localhost:8000/docs.

### Web app

Both the API (started with `JWT_SECRET` set, as above) and the web app must be running. In a second terminal, from the repository root:

```
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 and create an account. The web app talks to the API through its own `/api` routes and keeps your login token in an httpOnly cookie, so the browser never handles the token. By default it forwards to `http://localhost:8000`; set `API_URL` (server-side only) to change that. Checks: `npm test`, `npm run typecheck`, `npm run lint`, `npm run build`.

In production the app must be served over HTTPS, because the session cookie is `Secure` when `NODE_ENV=production`.

## API overview

| Route | Access |
|---|---|
| `POST /auth/register`, `POST /auth/login` | public |
| `GET /auth/me` | logged in |
| `POST /spaces`, `GET /spaces` | logged in (creating a space makes you its admin) |
| `GET /spaces/{id}/members` | viewer and up |
| `PUT /spaces/{id}/members`, `DELETE /spaces/{id}/members/{user_id}` | admin |
| `GET /spaces/{id}/analytics` | admin (question statistics for the space; `days` is 7, 30 or 90) |
| `GET /spaces/{id}/documents`, `GET /documents/{id}` | viewer and up |
| `POST /spaces/{id}/documents`, `POST /spaces/{id}/documents/upload`, `PUT` and `DELETE /documents/{id}` | editor and up (`PUT` accepts an optional `base_updated_at`; a stale one gets 409, omit it to overwrite) |
| `POST /ask` | logged in; searches only your spaces |
| `POST /ask/stream` | same as `/ask`, sent as one JSON object per line: `sources`, then `text` pieces, then `done` with the full `/ask` response |
| `GET /health` | public |

A space you are not a member of always looks like a space that does not exist (404).

Document responses include `updated_by_email` (the last editor, or null), `index_status` (`pending`, `indexed` or `failed`), `indexed_at` and `chunk_count`. Saving the document body again retries a failed index (a title-only save does not).

## Tests

From `backend`, with the virtual environment active (uses the `wayfind_test` database):

```
python -m pytest -q
```

## Retrieval evaluation

Compares vector-only, keyword-only and hybrid search on 86 questions about 16 documents of an
invented company, 24 of which the documents do not cover (writes an `eval-corpus` space into the
development database):

```
python -m app.eval.run_eval
```

A question counts as found only when the passage holding the answer is returned. Settings were
chosen on the "dev" half; the "test" half was kept for checking them. Hybrid search, before and
after reranking, rare-word weighting and the refusal cut-off were added:

| Test half (31 covered, 12 not covered) | Before | After |
|---|---|---|
| Right passage first | 0.61 | 0.77 |
| Right passage in the top 3 | 0.90 | 0.87 |
| Right passage in the top 5 | 0.97 | 0.90 |
| Covered questions kept | 1.00 | 0.97 |
| Uncovered questions refused | 0.00 | 0.58 |

One question is about 0.03 here, so small differences mean little. The same change on the 300 test
questions of the public SciFact benchmark (5,183 abstracts, script not included):

| SciFact | Before | After |
|---|---|---|
| Right document first | 0.48 | 0.60 |
| Right document in the top 5 | 0.73 | 0.81 |
| Median search time on a laptop CPU | 133 ms | 421 ms |

Searching with the earlier question matters for follow-ups. Over 40 second questions (28 follow-ups,
12 changes of topic), the right passage was in the top 5 for 0.80 of them using the new question
alone and for 1.00 with the earlier question added. These pairs are invented too.

## Known limitations

- No password reset, email verification, login rate limiting or token revocation before expiry
- Uploads have no size limit
- Request bodies through the web app's API proxy are capped at 25 MB (`MAX_REQUEST_BYTES`)
- A failed background reindex is reported as `index_status: failed` (details are only logged); saving the document body again retries it
- Unsaved-change warnings cover closing the tab and following in-app links; browser back/forward buttons are not guarded
- The evaluation documents and questions are invented and few, and answers written by Claude are not evaluated
- Claude decides whether sources disagree, and how often it is right has not been measured
- Unrelated questions are refused less often when they follow a covered one (4 of 24 in the evaluation, against 13 of 24 when asked first)
- Questions close to a document's topic but not answered by it often pass the refusal cut-off; Claude is told to say it could not find the answer
- Analytics only cover questions asked after analytics were added; the question log has no retention limit yet, and "unanswered" detection is only complete when Claude answers are configured
