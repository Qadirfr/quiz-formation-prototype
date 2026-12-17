"""Trainer display only: preserve the exam IDs used for access and assignments."""

_ARCHIVES = frozenset({"cdpo-ecrit-02-v1", "cdpo-ecrit-03-v1"})


def trainer_labels(exams):
    """Keep the original order within each group; never rename stored exams."""
    return {
        row["slug"]: ("Archive · " if row["slug"] in _ARCHIVES else "") + row["title"]
        for row in sorted(exams, key=lambda row: row["slug"] in _ARCHIVES)
    }
