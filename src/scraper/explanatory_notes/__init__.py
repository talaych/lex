"""The scraper's stages for an item's explanatory notes.

`fetch` downloads the explanatory notes, memoranda and policy notes that an item's metadata lists
(XML, HTML or PDF), keeping a hash of each document so that only what changed is stored again, and
`parse` converts them into `ExplanatoryNote` models linked to the provisions of the item's own
parsed model.

Nothing here imports `scraper.legislation`. What both areas use is in `scraper.http` and
`scraper.source`.
"""
