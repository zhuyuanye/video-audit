from app.services.aggregation_service import aggregate_hits
from app.services.milvus_service import VectorHit


def hit(frame, label, similarity):
    return VectorHit(id=frame, label=label, similarity=similarity)


def test_aggregation_formula_and_three_candidate_rules():
    result = aggregate_hits({0: [hit(0, "two", .85)], 1: [hit(1, "two", .86)], 2: [hit(2, "strong", .95)],
                             3: [hit(3, "average", .90), hit(3, "average", .90)]}, total_frame_count=4)
    by_label = {item.label: item for item in result.candidates}
    assert by_label["two"].is_candidate
    assert by_label["strong"].is_candidate
    assert by_label["average"].is_candidate
    assert by_label["two"].score == .86 * .5 + .855 * .3 + .5 * .2
    assert by_label["two"].strong_match_count == 0
