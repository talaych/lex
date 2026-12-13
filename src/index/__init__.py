"""The search index over legislation: records, vectors, a writer and a reader.

The scraper writes through this package and the API reads through it, so neither knows how the
store is laid out. The package depends on `model` and on Qdrant, and on nothing else of the
project.

An item of legislation, or of its explanatory notes, becomes records, and a record becomes one
Qdrant point:

    spec.py                      `EmbeddingSpec`: the settings that fix a collection's vectors
    tokens.py                    `Tokeniser`: counts the tokens of a text, as the embedding model
                                 does
    records.py                   `Record`, `Built`, the payload fields and their indexes, and the
                                 point id
    catalogue.py                 `Snapshot`: the identity and title of every item, which resolves
                                 titles and citations to items
    chunking.py                  cuts the text of a record into chunks that fit the model's input
    build.py                     `build_records`: a `Legislation` into a document record and
                                 provision records
    rooting.py                   `Rooting`: which provision record holds each provision, so that
                                 text can be linked to them
    build_explanatory_notes.py   `build_explanatory_note_records`: an item's explanatory notes
                                 into note records and passage records
    schema.py                    `Schema`: the fields and record builder of a collection
                                 (`PROVISIONS`, `AUXILIARY`)
    embed.py                     the `Embedder` interface, an OpenAI client, the embedding cache
    writer.py                    `Index`: the collection of a schema, `plan` and `apply`
    reader.py                    `Searcher`: hybrid search and lookups

The text of a provision comes from `model.render.text`. Sparse vectors are computed by Qdrant.

Records are described in `docs/index.md`.
"""
