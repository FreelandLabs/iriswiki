from iris_pipeline.rewrite import fk_grade, hard_words, hardest_sentences, readability, syllables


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


def test_glossary_words_do_not_raise_the_grade():
    text = "Kangaroos are marsupials. Marsupials carry babies in a pouch."
    plain = readability({"sections": [{"heading": "", "paragraphs": [text]}]})["grade"]
    with_gloss = readability({"sections": [{"heading": "", "paragraphs": [text]}],
                              "glossary": [{"word": "marsupials", "definition": "Animals with pouches."}]})["grade"]
    assert with_gloss < plain


def test_hardest_sentences_and_words():
    text = ("Cats nap. They play. Jerboas predominantly inhabit extraordinarily inhospitable environments "
            "throughout northern Africa and Asia.")
    assert hardest_sentences(text, set(), 1)[0].startswith("Jerboas")
    words = hard_words(text)
    assert "predominantly" in words and "cats" not in words



def test_long_sentence_is_named_in_the_reason():
    long = "Jerboas " + " ".join(["hop"] * 29) + "."
    r = readability({"sections": [{"heading": "", "paragraphs": ["Short one. " + long]}]})
    assert r["longest_sentence"] == long and r["longest_sentence_words"] == 30
