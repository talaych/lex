"""Readers for the Atom feeds of legislation.gov.uk.

    listing.py          the listing feeds (`/{type}/{year}/data.feed`), which the bulk scraper
                        walks and which tell the update scraper about new and edited items
    publication_log.py  the publication log (`/update/data.feed`), which records every
                        publication, republication and withdrawal on the site
    snapshot.py         the type facets of `/all/data.feed`, from which the registry of types is
                        checked

Each module has a function that builds a URL, one that parses a page of the feed, and one that
walks the pages. Pages are walked by building `page=N` and not by following `next` links, because
the first page of the publication log has a malformed `next` link.
"""
