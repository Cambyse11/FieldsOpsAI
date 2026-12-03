from fieldops.evaluation.retrieval import Target, load_gold, matches, score
from fieldops.synthetic.corpus import generate_corpus


def test_section_match_is_case_insensitive_substring() -> None:
    target = Target("SB-2026-014", "workaround")
    assert matches("SB-2026-014", "Service bulletin > Workaround", target)
    assert not matches("SB-2026-009", "Service bulletin > Workaround", target)
    assert matches("SB-2026-014", "anything", Target("SB-2026-014"))


def test_score_metrics() -> None:
    targets = (Target("A"), Target("B", "Steps"))
    results = [("X", "s"), ("B", "Proc > Steps"), ("A", "s"), ("Y", "s"), ("Z", "s")]
    s = score(results, targets, k=5)
    assert s.hit_at_1 == 0.0
    assert s.hit_at_k == 1.0
    assert s.recall_at_k == 1.0
    assert s.precision_at_k == 2 / 5
    assert s.reciprocal_rank == 0.5


def test_score_without_relevant_results() -> None:
    s = score([("X", "s")], (Target("A"),))
    assert (s.hit_at_k, s.recall_at_k, s.reciprocal_rank) == (0.0, 0.0, 0.0)
    assert score([], (Target("A"),)).hit_at_1 == 0.0


def test_gold_labels_reference_existing_documents_and_sections() -> None:
    """A typo in the gold file would silently lower every metric."""
    corpus = {d.key: d.body.lower() for d in generate_corpus()}
    gold = load_gold()
    assert len(gold) >= 30
    for query in gold:
        for target in query.targets:
            assert target.doc in corpus, (query.id, target.doc)
            if target.section:
                assert f" {target.section.lower()}\n" in corpus[target.doc], (query.id, target)
