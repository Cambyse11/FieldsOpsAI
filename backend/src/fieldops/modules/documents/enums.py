from enum import StrEnum


class DocumentType(StrEnum):
    MANUAL = "MANUAL"
    PROCEDURE = "PROCEDURE"
    TROUBLESHOOTING = "TROUBLESHOOTING"
    BULLETIN = "BULLETIN"


class IngestionStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class SearchMode(StrEnum):
    """Retrieval pipeline variants; all but `hybrid_rerank` exist for evaluation."""

    DENSE = "dense"
    KEYWORD = "keyword"
    HYBRID = "hybrid"
    HYBRID_RERANK = "hybrid_rerank"
