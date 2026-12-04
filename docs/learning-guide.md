# Learning guide

| Exercise | What to inspect | What to measure |
|---|---|---|
| Normalize and hash an article | `preprocessing.py`, then the ingestion RPC | Identical hashes after whitespace changes, different hashes after content changes |
| Trace a revision | `seo_ingest`, `documents`, `seo_revisions`, `chunks` | Which version search serves and whether a failed update preserves the previous version |
| Compare lexical and semantic evidence | Run `engine.py search` with “noindex”, then with “how do I keep this page out of Google?” | Evidence rank, similarity and whether the keyword stage matched |
| Tune retrieval | Change thresholds only in a test environment and run `evaluate.py` | Hit rate at 6, mean reciprocal rank and abstention |
| Validate a generated answer | Try `engine.py answer`, then request a ChatGPT synthesis using MCP | Each factual claim has a source passage that supports it |
| Model an SEO business outcome | Ask for migration triage on a staging URL list | Time to triage, indexed URL recovery and organic conversions after deployment |

For a first walkthrough, trace the domain migration question from the Python CLI through embedding, SQL ranking, passage retrieval and citation assembly. Then find one weak answer and add it to the evaluation cases before tuning search. Use a staging project or a rolled-back transaction for write experiments, and keep real analytics out of the public endpoint.
