# Topic pack: Jerboas, gerbils and kangaroos

Model: `claude-haiku-5-5` · LLM calls: 33

| Result | Count |
| --- | --- |
| pending | 5 |

## Needs your review

- [ ] **Jerboa** (`jerboa`): calibration: fewer than 3 packs published, so every article is reviewed; too thin after cuts (7 paragraphs, 86 words); fact check found 1 new or changed claim(s)
- [ ] **Mongolian gerbil** (`mongolian-gerbil`): calibration: fewer than 3 packs published, so every article is reviewed; fact check found 1 new or changed claim(s)
- [ ] **Kangaroo** (`kangaroo`): calibration: fewer than 3 packs published, so every article is reviewed; fact check found 1 new or changed claim(s)
- [ ] **Red kangaroo** (`red-kangaroo`): calibration: fewer than 3 packs published, so every article is reviewed
- [ ] **Eastern grey kangaroo** (`eastern-grey-kangaroo`): calibration: fewer than 3 packs published, so every article is reviewed

## How to review

1. Check out this branch, then run `streamlit run pipeline/review/app.py`.
2. Approve, edit or reject each escalated article; commit and push.
3. Run `iris publish-pack pipeline/packs/jerboas-gerbils-and-kangaroos.yaml`, commit, push, then merge this pull request.
