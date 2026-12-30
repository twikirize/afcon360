from enum import Enum


class IDKind(str, Enum):
    INTERNAL_FK = "internal_fk"
    CROSS_MODULE_REF = "cross_module"
    EXTERNAL_STRING_ID = "external_str"
    PUBLIC_ID = "public_id"


def id_kind_of(column) -> IDKind:
    """
    Resolve the identifier contract declared by a mapped SQLAlchemy column.

    Explicit metadata wins. Unannotated public_id columns are public IDs;
    string FKs to public_id are UUID references; other strings are opaque
    external references rather than implicitly UUID-shaped IDs.
    """
    if column is None:
        return IDKind.INTERNAL_FK

    tagged = column.info.get("id_kind")
    if tagged:
        return IDKind(tagged)

    if getattr(column, "name", None) == "public_id":
        return IDKind.PUBLIC_ID

    foreign_keys = list(getattr(column, "foreign_keys", ()) or ())
    if foreign_keys:
        target_name = next(iter(foreign_keys)).target_fullname.rsplit(".", 1)[-1]
        if target_name == "public_id":
            return IDKind.PUBLIC_ID
        return IDKind.INTERNAL_FK

    from sqlalchemy import String, Text
    if isinstance(column.type, (String, Text)):
        return IDKind.EXTERNAL_STRING_ID
    return IDKind.INTERNAL_FK
