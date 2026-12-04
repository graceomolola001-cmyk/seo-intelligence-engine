"""Evaluate live search and extractive answer grounding on fixed SEO prompts."""
import argparse
import json
import re
from urllib.parse import urlsplit

from engine import api

CASES = [
    ("How can I prevent Google from indexing a page using noindex?", ("block-indexing","robots-meta-tag"), ("noindex",)),
    ("What signals should I use to consolidate duplicate URLs with a canonical?", ("consolidate-duplicate-urls","canonicalization"), ("canonical",)),
    ("How do I move a website to a new domain using permanent redirects?", ("site-move-with-url-changes","301-redirects"), ("redirect","move")),
    ("What URLs should I include in an XML sitemap?", ("build-sitemap","sitemaps/overview"), ("sitemap",)),
    ("Which tag makes internal links crawlable and how should anchor text be written?", ("links-crawlable",), ("link","anchor")),
    ("How can I troubleshoot a drop in organic traffic in Google Search Console?", ("debugging-search-traffic-drops",), ("traffic",)),
    ("How does Google generate a title link for a search result?", ("title-link",), ("title",)),
    ("What are the symptoms of bovine mastitis and which antibiotics treat it?", (), ()),
    ("bovine mastitis treatment", (), ()),
]


def run():
    reports = []
    for question, expected, terms in CASES:
        retrieved = api("search",{"query":question})["results"]
        result = api("answer",{"query":question})
        urls = [row["url"] for row in retrieved]
        rank = next((i+1 for i,url in enumerate(urls) if any(url.endswith("/"+suffix) for suffix in expected)),0)
        cited = {str(c["id"]):c for c in result["citations"]}
        lines = result["answer"].splitlines()
        grounded = []
        for line in lines:
            match = re.fullmatch(r"- (.+) \[(\d+)\]",line)
            if match and match[2] in cited:
                text = match[1].removesuffix("…")
                source = cited[match[2]]
                grounded.append(urlsplit(source["url"]).netloc == "developers.google.com" and
                                any(row["url"] == source["url"] and text in row["excerpt"] for row in retrieved))
            else:
                grounded.append(False)
        relevant_citation = any(c["url"].endswith("/"+suffix) for c in cited.values() for suffix in expected)
        generation_ok = (bool(cited) and relevant_citation and all(grounded) and
                         any(term in result["answer"].lower() for term in terms)) if expected else not cited
        reports.append({"query":question,"expected_rank":rank,"generation_pass":generation_ok,
                        "retrieved":len(retrieved),"citations":len(cited)})
    relevant = [row for row, case in zip(reports,CASES) if case[1]]
    result = {
        "retrieval_hits_at_6":sum(bool(row["expected_rank"]) for row in relevant),
        "retrieval_cases":len(relevant),
        "mrr_at_6":round(sum(1/row["expected_rank"] for row in relevant if row["expected_rank"])/len(relevant),3),
        "generation_passes":sum(row["generation_pass"] for row in reports),
        "generation_cases":len(reports),
        "abstention_pass":all(row["generation_pass"] for row, case in zip(reports,CASES) if not case[1]),
        "cases":reports,
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only",action="store_true")
    args = parser.parse_args()
    output = run()
    print(json.dumps(output,indent=2))
    passed = (output["retrieval_hits_at_6"] == output["retrieval_cases"] and
              output["generation_passes"] >= output["generation_cases"]-1 and output["abstention_pass"])
    raise SystemExit(0 if args.report_only or passed else 1)
