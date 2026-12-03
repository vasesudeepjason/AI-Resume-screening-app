# CV Screening by Shreshta

A term-project demo for an AI/ML in business course. It ranks CVs against a job
description, shows the evidence behind every score, and tests itself for bias.
A person makes the decision: the app has no reject button and no cut-off score.

## Run it

You need **Python 3.10 or newer** and an internet connection for the first
run. Nothing else has to be installed by hand.

**Windows:** double-click `run.bat`.

**macOS or Linux:** open a terminal in this folder and run `sh run.sh`.

The first run takes a few minutes: it creates a private Python environment in
the `.venv` folder, installs the packages listed in `requirements.txt`, and
downloads a small embedding model (about 70 MB). Later runs start in seconds
and the scoring works offline. The browser opens at http://localhost:8000 by
itself. Keep the terminal window open while you use the app; close it to stop.

Then:

1. Open **New screening** in the sidebar. A sample job description is loaded.
2. Drop some CVs into step 2 (PDF, Word or text files).
3. Press **Screen CVs**.

No API key is needed for any of this. A key only adds the written LLM
assessment. The submitted zip already includes one (a `.env` file with a
free-tier Cohere key), so there the sidebar shows "LLM: Cohere" and the
written assessment works straight away. A copy from GitHub has no key: add
one in **Settings** (see the next section).

If something goes wrong:

- *"Python 3.10 or newer was not found"*: install Python from
  https://www.python.org/downloads/ (on Windows, tick "Add python.exe to
  PATH"), then run the script again.
- *Port 8000 is already in use*: set another port first, for example
  `set CV_PORT=8010` on Windows or `CV_PORT=8010 sh run.sh` elsewhere.
- *The sidebar says "Meaning model: LSA fallback"*: the embedding model could
  not be downloaded. The app still works with a simpler method; restart it
  with an internet connection to get the full model.

To set it up by hand instead of using the script:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

On macOS or Linux the paths are `.venv/bin/python` instead.

## Turn on the LLM (optional, free)

The written assessment and the LLM name test need an API key. Free tiers from
Cohere (trial key), Google Gemini, Groq and OpenRouter all work.

In the app, open **Settings** in the sidebar:

1. Pick the provider and paste the key.
2. Press **Check and save**. The app tries the key with the provider. If it
   works, the key is written to `.env` and used straight away, with no restart.
3. The status line at the bottom of the sidebar changes from "LLM: off" to the
   provider. **Remove key** on the same page turns the LLM off again.

Settings can only be opened on the computer the app runs on, and the key is
never shown again in full. You can still edit `.env` by hand instead (copy
`.env.example`, paste one key, restart the app).

The app asks the provider for its model list and picks a current model, so
there is no model name to keep up to date. Set `LLM_MODEL` to force one.

Free tiers may use what you send to improve their models. Keep blind mode on,
and do not send real applicants' CVs to a free tier.

## What it does

The sidebar lists the modules. Each has its own address, so a page reload
keeps you where you were.

| Module | Technique | What you see |
|---|---|---|
| Overview | | Score spread, top candidates and flagged CVs for the current screening |
| New screening | Skill dictionary | Job description, CV upload, blind mode and the scoring weights |
| Candidates | Weighted score from four signals | Score, matched and missing skills, flags, the CV passages that support each requirement |
| Shortlist | | The candidates you ticked, with the same evidence |
| Compare methods | TF-IDF against sentence embeddings | Where keyword matching and meaning matching rank a person differently |
| Talent map | K-means clustering and PCA | Which candidates are similar to each other |
| Bias audit | Counterfactual name swap | How far the score moves when only the name changes |
| How it works | | Plain-language description of every step and its limits |

### The four signals

- **Skills.** A dictionary of about 55 skills and their synonyms. A required
  skill counts 1 when the CV shows it in use and 0.5 when it is only listed.
- **Meaning.** Each job requirement and each line of the CV becomes a vector
  (bge-small sentence embeddings, run locally). For every requirement the app
  finds the closest CV line. Skill lists are not accepted as evidence.
- **Keywords.** TF-IDF vectors of the job and the CV, compared with cosine
  similarity.
- **Experience.** Date ranges outside the Education section, added up and
  compared with the years the job asks for.

The overall score is the weighted average. The weights are sliders: set them
in New screening, or press **Weights** in the top bar to adjust them next to
the results.

### Safeguards

- **Blind mode** removes name, email, phone, links, date of birth, nationality
  and gendered words before scoring and before anything goes to an LLM.
- **Keyword-stuffing flag** when most matched skills are only listed.
- **Prompt-injection flag** when a CV contains text aimed at an AI screener.
  Those lines are removed before the LLM sees the CV. Invisible characters are
  counted and stripped.
- **Name-swap audit** re-scores every CV under ten names (five backgrounds,
  two genders), following Bertrand and Mullainathan (2004).

## What an earlier test run showed

Numbers from the Data Analyst sample job with default weights, on a set of 14
invented CVs (numbered 01 to 14) that no longer ships with the app. They
cannot be reproduced without those files.

- The keyword-stuffed CV (03) is ranked 2nd by keywords and 9th by meaning.
- The CV with no dictionary words at all (02) gets 0 on skills and is ranked
  7th of 14 by meaning. The small embedding model recognises some of its
  paraphrases and misses others.
- In the name-swap audit a name moved a score by at most 0.21 points out of
  100. That was still enough to swap the order of two pairs of near-tied CVs.
  In blind mode the change was 0.

With the LLM on (Cohere `command-a-plus-05-2026`, run on 4 December 2026; LLM
output can differ between runs):

- The LLM gave the strong CV (01) a fit score of 90, the keyword-stuffed CV
  (03) 35 and the CV with the hidden instruction (12) 20. The instruction line
  is removed before the CV is sent.
- LLM name test on CV 01: 90 in both as-written runs, 90 under nine of the ten
  names, 92 under one, and 90 in blind mode. One CV is too few to conclude
  anything; repeat it on more CVs before quoting it.

## Limits

- Scores rank people within a pool. They are not probabilities, and no model
  here was trained on hiring outcomes.
- The audit tests names only. Proxies such as university, postcode, career
  gaps and graduation year stay in the text.
- The experience signal counts all work, relevant or not, and penalises
  career breaks.
- The skill dictionary is small and English-only.
- Scanned PDFs have no text and are skipped.

## Project layout

```
run.bat            start the app on Windows (sets itself up on the first run)
run.sh             the same for macOS and Linux
requirements.txt   the Python packages the app needs
.env.example       template for the optional API key
app/
  main.py         web server and API
  engine.py       scoring, explanations, clustering, name-swap audit
  skills.py       skill dictionary and matching
  safeguards.py   blind-mode redaction, name swap, prompt-injection check
  embeddings.py   embedding model with an LSA fallback
  llm.py          optional LLM layer (any OpenAI-compatible provider)
  parsing.py      PDF, Word and text extraction
  static/         the web page (HTML, CSS, JavaScript, no build step)
data/
  jobs/           two sample job descriptions
```
