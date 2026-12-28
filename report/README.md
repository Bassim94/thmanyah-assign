# Report

The final report covers all six tasks: the steps, the reasons, diagrams, evidence, problems and next steps.

| File | Language |
|---|---|
| [`Report-Arabic.pdf`](Report-Arabic.pdf) | Arabic |
| [`Report-English.pdf`](Report-English.pdf) | English, with the same content |

| Path | Contents |
|---|---|
| `screenshots/` | Evidence for each task, named `<task>-<description>.png` |
| `source/` | The text of both reports in Markdown, and the page style |
| `build.py` | Builds both PDFs from `source/` and `screenshots/` |
| [`demo-video/`](demo-video/) | The demo video in Arabic, with its contents |

## Build the PDFs

Requires Python 3.9 or later, Microsoft Edge or Google Chrome, and an internet connection for the diagrams.

```bash
pip install markdown-it-py pypdf
python build.py
```

Check screenshots for credentials, account IDs and IP addresses before committing them.
