from evaluation.splits import loco_folds
from loco_fixtures import records


def test_each_fold_holds_out_one_whole_cluster():
    recs = records()
    folds = loco_folds(recs, ["a", "b", "c", "empty"])
    assert [f.held_out for f in folds] == ["a", "b", "c"]
    for fold in folds:
        assert {r.cluster for r in fold.test} == {fold.held_out}
        assert fold.held_out not in {r.cluster for r in fold.train}
        assert len(fold.train) + len(fold.test) == len(recs)
