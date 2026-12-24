from pgvector import Vector


def vector_search(conn, query_vec, space_ids, limit=20):
    if not space_ids:
        return []
    vec = Vector(query_vec)
    return conn.execute(
        """SELECT c.id, c.document_id, d.title, d.updated_at, c.text, 1 - (c.embedding <=> %s) AS similarity
           FROM chunks c
           JOIN documents d ON d.id = c.document_id
           WHERE d.space_id = ANY(%s)
           ORDER BY c.embedding <=> %s, c.id
           LIMIT %s""",
        (vec, list(space_ids), vec, limit),
    ).fetchall()
