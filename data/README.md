# Handbook data

- `handbook.pdf` (git-ignored): save the [member handbook](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) here. It is Aetna's document, so this public repo does not republish it. `python -m nora.handbook.ingest` tries to download it. If the site refuses, save it with a browser and add its path to that command.
- `handbook.json` (git-ignored): the structured version, built with `python -m nora.handbook.ingest`.
- `chart_transcripts.json`: a hand transcription of the two pages that are pictures.
