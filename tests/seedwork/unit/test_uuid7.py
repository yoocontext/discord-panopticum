from seedwork.uuid7_gen import uuid7_factory


def test_uuid7_factory_returns_distinct_version_seven_ids() -> None:
    first = uuid7_factory()
    second = uuid7_factory()

    assert first.version == second.version == 7
    assert first != second
