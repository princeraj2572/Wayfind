def keyword_search(conn, question, space_ids, limit=20):
    """Any shared word is a match; words that are rare in these spaces count for more than common ones."""
    if not space_ids:
        return []
    # to_tsvector splits the question exactly like the stored text, so codes such as E-4021 match.
    return conn.execute(
        """WITH words AS (
               SELECT unnest(tsvector_to_array(to_tsvector('english', %(question)s))) AS word
           ), matches AS (
               SELECT c.id, count(*) OVER (PARTITION BY w.word) AS chunks_with_word
               FROM words w
               JOIN chunks c ON c.tsv @@ quote_literal(w.word)::tsquery
               JOIN documents d ON d.id = c.document_id
               WHERE d.space_id = ANY(%(spaces)s)
           ), total AS (
               SELECT count(*)::float AS chunks FROM chunks c JOIN documents d ON d.id = c.document_id
               WHERE d.space_id = ANY(%(spaces)s)
           ), scores AS (
               SELECT id, count(*) AS words_found,
                      round(sum(ln(1 + (SELECT chunks FROM total) / chunks_with_word))::numeric, 6) AS score
               FROM matches GROUP BY id ORDER BY score DESC, id LIMIT %(limit)s
           )
           SELECT c.id, c.document_id, d.title, d.updated_at, c.text,
                  s.words_found = (SELECT count(*) FROM words) AS has_every_word
           FROM scores s JOIN chunks c USING (id) JOIN documents d ON d.id = c.document_id
           ORDER BY s.score DESC, c.id""",
        {"spaces": list(space_ids), "question": question, "limit": limit},
    ).fetchall()
