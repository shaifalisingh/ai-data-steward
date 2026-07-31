"""Real Ollama embedding call + real Snowflake VECTOR storage + real
VECTOR_COSINE_SIMILARITY search."""
from steward.embeddings import embed_and_store_table, embed_text, semantic_search


def test_embed_text_returns_768_real_floats():
    vector = embed_text("a table storing customer email addresses")
    assert len(vector) == 768
    assert all(isinstance(x, float) for x in vector)


def test_semantic_search_ranks_the_relevant_table_first(conn, customer_profile_table):
    embed_and_store_table(conn, customer_profile_table, "Stores customer profile data including email address, phone number, and home address.")

    results = semantic_search(conn, "which table has customer email addresses?", limit=5)
    assert len(results) > 0
    top = results[0]
    assert top["table"] == "CUSTOMER_PROFILE"
    assert 0.0 <= top["similarity"] <= 1.0
