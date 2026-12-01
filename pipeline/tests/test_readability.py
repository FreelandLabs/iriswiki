from iris_pipeline.rewrite import fk_grade, readability, syllables


def test_syllables():
    assert syllables("cat") == 1
    assert syllables("rabbit") == 2
    assert syllables("encyclopedia") >= 5


def test_easy_text_scores_low_and_hard_text_high():
    easy = "The cat sat on the mat. It was a big cat. The cat liked to nap in the sun."
    hard = ("The phylogenetic classification of lagomorphs remains contested, notwithstanding considerable "
            "morphological and molecular evidence accumulated throughout the twentieth century.")
    assert fk_grade(easy) < 3
    assert fk_grade(hard) > 12


def test_readability_counts():
    r = readability({"sections": [{"heading": "", "paragraphs": ["Rabbits hop. They eat [[Grass|grass]]."]}]})
    assert r["paragraphs"] == 1 and r["words"] == 5 and r["longest_sentence_words"] == 3
