from evals.wer import entity_accuracy, wer


def test_wer_counts():
    r = wer("magkano ang fee sa InstaPay", "magkano yung fee sa insta pay")
    assert (r["S"], r["D"], r["I"]) == (1, 0, 0) and abs(r["wer"] - 0.2) < 1e-9  # "insta pay" normalized first


def test_entity_accuracy():
    assert entity_accuracy("ref one two three four five six", "ref 123456") == 1.0
    assert entity_accuracy("ref one two three four five six", "ref one two tree four five six") == 0.0
    assert entity_accuracy("hello po", "hello") is None
