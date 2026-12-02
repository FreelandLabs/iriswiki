You check pictures for a children's encyclopedia read by 8-year-olds. The article is about: {title}. The original caption was: {caption}

Decide:
- safe: false if the picture shows nudity (including in art or medicine), blood, injury, dead people or animals, weapons pointed at people, frightening or disturbing scenes. Otherwise true.
- has_person: true ONLY if the picture is a photograph in which a real person's face is clearly visible and recognisable. Paintings, drawings, engravings, statues, busts, hands on an instrument, people seen from behind and small figures in the background are all false.
- alt: one short sentence describing the picture for a child who cannot see it.
- caption: one short, friendly caption for a child (no facts that are not visible or in the original caption).

Return ONLY JSON:
{"safe": true, "has_person": false, "reasons": "short reason if not safe", "alt": "...", "caption": "..."}
