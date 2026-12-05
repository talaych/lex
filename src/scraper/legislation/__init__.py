"""The scraper's stages for an item's legislation text.

`fetch` downloads an item's raw source (its CLML, or its PDF if it has no CLML text), `transcribe`
decides how each PDF is read and has a vision model transcribe those that need it (`vision` is
the model client, its settings and its page cache), and `parse` converts the raw source into the
`Legislation` model and compares it with what was parsed before.

Nothing here imports `scraper.explanatory_notes`. What both areas use is in `scraper.http` and
`scraper.source`.
"""
