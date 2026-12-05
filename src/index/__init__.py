"""The search index over legislation: records, vectors, a writer and a reader.

The scraper writes through this package and the API reads through it, so neither knows how the
store is laid out. The package depends on `model` and on Qdrant, and on nothing else of the
project.

An item of legislation becomes records, and a record becomes one Qdrant point:

    spec.py       `EmbeddingSpec`: the settings that decide what a record's vectors are
    tokens.py     `Tokeniser`: counting the tokens of a text, as the embedding model does
    records.py    `Record`, the payload fields and their indexes, and the point id
    build.py      `build_records`: a `Legislation` into a document record and provision records
    embed.py      the `Embedder` interface, an OpenAI/Azure OpenAI client, and the embedding cache
    writer.py     `Index`: the collection, `plan` and `apply`
    reader.py     `Searcher`: hybrid search and lookups

The text of a provision comes from `model.render.text`. Sparse vectors are computed by Qdrant.

Records are described in `docs/index.md`.
"""
