"""MediFlow model-serving tier (AUD-027).

A small FastAPI service that hosts the retrieval models (the sentence-
transformers embedding model and the cross-encoder reranker) outside the API
process, so they can be isolated and scaled independently of it. Run it with
``python -m app.model_server``; the API uses it when ``MODEL_SERVER_URL`` is set
(``app.rag.remote_models``).

It holds no database, JWT or LLM credentials: only its own bearer token.
Request texts can contain patient context, so they are never logged; only
counts and latencies are.
"""
