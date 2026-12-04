# SEO Intelligence Engine

Cloud RAG for technical SEO, research, strategy and writing for graceomolola.com. Python handles source policy, preprocessing, ingestion and evaluation. Supabase hosts Postgres, pgvector, GTE-small inference, a read-only MCP server and the evidence API. The HTTP answer endpoint produces source-linked extracts. ChatGPT uses MCP evidence to synthesize recommendations and write.

## Try it

Requires Python 3.10+ and internet access. The Python CLI uses the standard library.

```bash
python engine.py search "What signals help Google choose a canonical URL?"
python engine.py answer "How should I redirect URLs during a domain migration?"
python engine.py catalog
python -m unittest discover -s tests -v
python evaluate.py
```

The API base is [the Supabase Edge function](https://nviglxcxpcimjuroiwoj.supabase.co/functions/v1/seo-engine/health). Send JSON such as `{"query":"How do canonical URLs work?","limit":6}` to `POST /search` or `POST /answer`. The latter may abstain. The reference endpoints expose only public, licensed excerpts. Keep private site data out of search queries. Ingestion and embedding writes require verified GitHub identity or an expiring operator credential. See the [architecture](docs/architecture.md) for the trust boundaries and daily quota.

## Knowledge updates

[SEO knowledge refresh](.github/workflows/seo-refresh.yml) runs Tuesdays and Fridays at 03:23 UTC (04:23 WAT), on relevant changes to main, and on manual dispatch. The job uses GitHub-hosted runners and short-lived OpenID Connect credentials. Edit `data/sources.json` to add reviewed Google Search Central URLs. Run `python engine.py ingest --dry-run` to check eligibility and extraction from Codespaces.

Google Search Central is the active text source. Search Engine Journal, Search Engine Land, Ahrefs and Moz are link-only references until reuse permission is established. The initial three starter summaries remain in `data/seo_documents.json` for continuity. The runtime uses reviewed, attributed passages from the publisher. See the [source policy](docs/architecture.md#source-policy).

## ChatGPT

Open the [private SEO Intelligence Engine plugin](https://chatgpt.com/plugins/plugins_6b12ea715c088191a890d0b9a8fb7102) while signed into the owner account. The repository includes the [plugin source](integrations/seo-intelligence-engine/). The remote MCP endpoint is:

```text
https://nviglxcxpcimjuroiwoj.supabase.co/functions/v1/seo-engine/mcp
```

It publishes two read-only tools, `search` and `fetch`. A signed-in ChatGPT Work conversation successfully called both tools over HTTPS and cited the retrieved source. The private plugin is visible on the account. Its native tools did not appear in the tested web composer.

Use this prompt in Work when the plugin tools are unavailable:

> Use the SEO Intelligence Engine to answer my SEO question. In the Work runtime, call `https://nviglxcxpcimjuroiwoj.supabase.co/functions/v1/seo-engine/mcp` over HTTPS using JSON-RPC `tools/call`. Call `search` with `{"query":"MY SEO QUESTION"}`, then call `fetch` with `{"id":"PASSAGE ID"}` for the strongest result. Cite the original publisher URL and flag gaps in the evidence.

See [verification](docs/test-results.md) for the latest recorded results.

## Study the system

- [Architecture and operations](docs/architecture.md)
- [AI Engineering learning guide](docs/learning-guide.md)
- [Engineering decision log](docs/decisions.md)
- [Test results](docs/test-results.md)
