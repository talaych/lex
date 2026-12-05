"""User-facing API with search and retrieval endpoints over the index.

It depends on `index`, `model` and `utils`, and never imports `scraper`.

    app.py         the FastAPI application and its endpoints
    config.py      settings, from environment variables
    documents.py   loads a document's parsed model through the index's document record
    search.py      provision search, document search pooled from provisions and titles, and note search
    outline.py     structure, provisions by URI or number, and defined terms of a document
    notes.py       notes of an item: their records, the passages that explain a provision, files
    schemas.py     request and response models
"""
