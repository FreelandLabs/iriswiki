from iris_pipeline.clean import clean_html, strip_links

HTML = """
<div class="mw-parser-output">
<div class="hatnote">For other uses, see Rabbit (disambiguation).</div>
<table class="infobox"><tr><td>Infobox stuff</td></tr></table>
<figure typeof="mw:File/Thumb"><a href="/wiki/File:Bunny_photo.jpg" class="mw-file-description"><img src="x.jpg"></a>
<figcaption>A rabbit in a garden</figcaption></figure>
<p>Rabbits are small <a href="/wiki/Mammal" title="Mammal">mammals</a> in the family
<a href="/wiki/Leporidae">Leporidae</a>.<sup class="reference"><a href="#cite-1">[1]</a></sup> They live on every
continent except <a href="https://example.com/antarctica">Antarctica</a>.</p>
<p>Short.</p>
<div class="mw-heading mw-heading2"><h2 id="Diet">Diet</h2></div>
<p>Rabbits eat grass, leafy weeds and vegetables. They also eat <a class="new" href="/w/index.php?title=Nope">hay</a> every day.</p>
<div class="mw-heading mw-heading2"><h2 id="Personal_life">Personal life</h2></div>
<p>This section should be dropped by the tier rules because of its heading.</p>
<div class="mw-heading mw-heading2"><h2 id="References">References</h2></div>
<p>Reference text that must never appear in the output at all.</p>
</div>
"""


def test_clean_structure_and_links():
    art = clean_html("Rabbit", HTML, ["personal life"])
    headings = [s.heading for s in art.sections]
    assert headings == ["", "Diet"]
    lead = art.sections[0].paragraphs[0]
    assert "[[Mammal|mammals]]" in lead
    assert "[[Leporidae|Leporidae]]" in lead
    assert "example.com" not in lead and "Antarctica" in lead  # external link -> plain text
    assert "[1]" not in lead
    assert "Short." not in art.text()  # too short to keep
    assert "hay" in art.sections[1].paragraphs[0] and "[[" not in art.sections[1].paragraphs[0]  # red link
    assert "Personal life" in art.dropped_sections and "References" in art.dropped_sections
    assert "Infobox" not in art.text() and "disambiguation" not in art.text()
    assert art.links == {"Mammal", "Leporidae"}
    assert [i.file for i in art.images] == ["Bunny photo.jpg"]
    assert art.images[0].caption == "A rabbit in a garden"


def test_strip_links():
    assert strip_links("A [[Mammal|mammal]] here") == "A mammal here"
