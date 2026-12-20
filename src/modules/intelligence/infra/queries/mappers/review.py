from sqlalchemy import RowMapping

from modules.intelligence.application.contracts.review import Candidate


def candidate(*, row: RowMapping) -> Candidate:
    return Candidate(
        topic=row.topic,
        revision=row.revision,
        discussions=row.discussions,
        authors=row.authors,
        remaining=row.remaining,
    )
