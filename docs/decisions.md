# Engineering decision log

| Decision | Rationale | Revisit when |
|---|---|---|
| Extend existing Postgres tables in place | The project had a 384-dimensional pgvector column and existing source and chunk IDs | A separate private corpus or tenancy is needed |
| Keep Python and the standard library for ingestion and evaluation | Codespaces and CI can run both without a framework or a third-party package | More publishers need parsers with different document models |
| Use managed GTE-small for both chunk and query embeddings | Existing vector dimensions fit. A single embedding family avoids incompatible spaces | Measured retrieval gaps justify a model comparison |
| Split cloud embedding requests and publish atomically | Multi-embedding requests hit hosted CPU limits. Chunk calls distribute compute while preserving a transactional commit | The inference layer supports a stable batch endpoint |
| Rank with exact similarity and lexical search | Transparent, reproducible retrieval for the starter corpus | Corpus size or measured latency calls for an HNSW and index plan |
| Use citation-bearing extracts in the API, then synthesize in ChatGPT | The reference API can provide grounded answers without a paid model account | Generalized answer synthesis needs integrations beyond ChatGPT |
| Index only explicitly reusable Google pages at launch | The reviewed pages carry CC BY 4.0 notices. Other publishers stay link-only until evidence of permission is recorded | Publisher grants or opens suitable terms |
| Use GitHub OIDC for unattended refresh | The public repository can avoid static write keys in Actions | A different job runner is needed |
| Keep MCP read-only | It shares the indexed public reference library and requires no database credentials on the client | A private corpus is added |
