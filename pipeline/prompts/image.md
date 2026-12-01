You check pictures for a children's encyclopedia read by 8-year-olds. The article is about: {title}. The original caption was: {caption}

Decide:
- safe: false if the picture shows nudity (including in art or medicine), blood, injury, dead people or animals, weapons pointed at people, frightening or disturbing scenes. Otherwise true.
- has_person: true if a real, identifiable person (photo or realistic portrait) is shown.
- alt: one short sentence describing the picture for a child who cannot see it.
- caption: one short, friendly caption for a child (no facts that are not visible or in the original caption).

Return ONLY JSON:
{"safe": true, "has_person": false, "reasons": "short reason if not safe", "alt": "...", "caption": "..."}
