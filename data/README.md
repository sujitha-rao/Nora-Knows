# Handbook data

- `handbook.pdf` (git-ignored): save the [member handbook](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) here. It is Aetna's document, so this public repo does not republish it. `python -m nora.handbook.ingest` tries to download it. If the site refuses, save it with a browser and add its path to that command.
- `handbook.json` (git-ignored): the structured version, built with `python -m nora.handbook.ingest`.
- `chart_transcripts.json`: the words from the handbook's pictures, typed out by hand: the two pages that are charts, and pictures such as the sample ID card. It also says where each picture and chart row is.

**The words in `chart_transcripts.json` are Aetna's, not ours.** The project's MIT License does not cover them, and you may not reuse them under it. They are here because Nora can't read those pictures from the PDF, and without them she could not answer questions about the charts. Aetna has not checked them, and this project claims no right to them. If Aetna asks, remove the file. The note at the top of the file says this too.
