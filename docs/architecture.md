# Architecture and operations

```mermaid
flowchart TD
    Source["Google Search Central"] --> Ingest["Python on GitHub Actions"]
    Ingest --> Edge["Supabase Edge API"]
    Edge <--> DB["Postgres and pgvector"]
    Chat["ChatGPT MCP client"] <--> Edge
    Edge --> GTE["GTE-small embeddings"]
```

## Ingestion

1. Python reads the curated list in `data/sources.json`, checks robots.txt, requests English pages and validates canonical URLs, page-level restrictions and explicit licensing.
2. The parser keeps article text and removes interface elements, assets, code examples and excluded sections. The existing normalizer applies NFC and collapses whitespace. Longer pages retain a bounded prefix.
3. Python splits text by word boundaries with bounded overlap. An authenticated probe checks the SHA-256 fingerprint before expensive inference. If needed, Python obtains each 384-dimensional vector separately and submits all chunks together.
4. A transaction locks the collection for writes, checks exact document deduplication, archives prior normalized content when it changes and replaces the chunk set atomically. A failed embedding leaves the previous version available. Recheck updates the check date independently of the publisher's update date.

Existing document and chunk tables are reused. The unchanged path preserves embeddings and citation IDs. Changed chunks receive new IDs. Source withdrawal suppresses both search and passage fetch.

## Retrieval and generation

The API vectorizes the question with GTE-small. Postgres ranks cosine similarity and English full-text matches separately, combines their reciprocal ranks, and reranks with similarity, authority and source update date. Results are limited per document. Google is the only indexed publisher at launch, so authority provides no differentiation within the current collection. The small corpus uses exact cosine search. The full-text GIN index is available for a larger filtered query plan. Monitor `EXPLAIN` before adding approximate nearest-neighbour infrastructure.

The answer API selects relevant passages, chooses source-supported sentences and attaches numbered citations. It abstains when relevance is weak. ChatGPT uses the MCP search and fetch results to compose the strategy, audit or draft. Site-specific traffic, indexing and attribution claims require current site data outside this knowledge base.

## Source policy

| Publisher | Runtime behavior | Permission basis |
|---|---|---|
| Google Search Central | Fetch and index eligible article text with attribution | [Google Developers site policy](https://developers.google.com/terms/site-policies) and explicit CC BY 4.0 notice on each page |
| Search Engine Journal | Catalog link | Article ingestion disabled until explicit reuse permission is established |
| Search Engine Land | Catalog link | Article ingestion disabled until explicit reuse permission is established |
| Ahrefs | Catalog link | Article ingestion disabled until explicit reuse permission is established |
| Moz | Catalog link | Article ingestion disabled until explicit reuse permission is established |

Publisher requests are paced and redirects never leave the approved path automatically. The crawler checks its own robots identity and Google-Extended and honors relevant page restrictions conservatively. Requests that show a removal, access restriction or a changed canonical make the prior article unavailable. A public link, a feed and an accessible robots rule each serve a distinct purpose. Check terms, licence, attribution, automated-access permission and whether the resulting excerpts can be served before adding any new publisher adapter.

## Runtime and security

- Supabase Edge supplies its own service credential server-side. Database tables use row-level security and revoke public project roles. A service-only RPC writes evidence, and direct public Data API access is denied.
- Write and embedding requests require signed GitHub OIDC tokens scoped to the repository ID, owner ID, workflow path, main branch, runner, audience and event. An expiring bootstrap credential can be whitelisted by SHA-256 digest for a one-off repair, then revoked.
- The public read API serves licensed reference data over HTTPS. It validates request shape and length, rejects cross-origin requests from browsers, and caps database-backed reads at 750 per UTC day. No user queries are stored in the knowledge base.
- MCP uses stateless Streamable HTTP. It supports initialization, tool discovery, search and fetch. It exposes no write tools. Keep private evidence in separate authenticated storage before extending the read surface.
- The runtime uses the existing Supabase project. GitHub-hosted standard runners in the public repository handle ingestion. No paid model API or local model server is required.

## Troubleshooting and maintenance

Inspect Actions and Supabase Edge logs for failed runs. Check `/health`, then try a known query in `/search` to verify inference and database access. A passed health check shows the entry point is responding. A failed run can be retried safely through Actions. Check source licensing and canonical changes before reintroducing withdrawn pages.

The checked-in base migration extends the original tables, so restore the original table layouts in a new project before applying it. Managed deployment history records the SQL executed on the existing project. Changes to the edge handler must be deployed separately. An application rollback redeploys known-good Edge code and pauses the workflow if needed. Preserve database revisions during rollback.
