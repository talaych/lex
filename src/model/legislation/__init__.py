"""The legislation model, and the conversions of CLML and PDF sources into it.

`legislation.py` defines the model: `LegislationMetadata` and `Legislation`, and the classes that
make up the metadata. They are re-exported here, so that `from model.legislation import Legislation`
is how the rest of the code names them. The package root imports nothing but that module, so
importing a model type never loads a converter.

    legislation.py   the model
    clml/            CLML into a `Legislation`: `Parser`, which builds on the content layers of
                     `model.clml`, and the conversion of the metadata
    pdf/             PDF into the body of a `Legislation`, for items with no CLML text
"""

from model.legislation.legislation import (
    AlternativeName,
    AlternativeNumber,
    AssociatedDocument,
    AssociatedKind,
    AttachedTo,
    CitingItem,
    Classification,
    Commentary,
    CommentaryType,
    Creator,
    CurrentStatus,
    Dates,
    DocumentStatus,
    EUMetadata,
    Footnote,
    InForceStatus,
    Laid,
    LaidBefore,
    Legislation,
    LegislationMetadata,
    MarginNote,
    MinorType,
    Moment,
    ProvisionLink,
    Related,
    Relation,
    Source,
    SourceKind,
    Subject,
    Treaty,
    VersionInfo,
)

__all__ = [
    "AlternativeName",
    "AlternativeNumber",
    "AssociatedDocument",
    "AssociatedKind",
    "AttachedTo",
    "CitingItem",
    "Classification",
    "Commentary",
    "CommentaryType",
    "Creator",
    "CurrentStatus",
    "Dates",
    "DocumentStatus",
    "EUMetadata",
    "Footnote",
    "InForceStatus",
    "Laid",
    "LaidBefore",
    "Legislation",
    "LegislationMetadata",
    "MarginNote",
    "MinorType",
    "Moment",
    "ProvisionLink",
    "Related",
    "Relation",
    "Source",
    "SourceKind",
    "Subject",
    "Treaty",
    "VersionInfo",
]
