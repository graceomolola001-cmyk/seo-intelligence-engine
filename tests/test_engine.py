import unittest
from pathlib import Path

from engine import PolicyExcluded, article, chunk
from preprocessing import clean_text, generate_hash


URL = "https://developers.google.com/search/docs/test"
TEXT = "This source explains crawling and indexation for a public website. " * 20
HTML = f"""
<html><head><link rel="canonical" href="{URL}"></head><body>
<article><div class="devsite-article-body clearfix">
<h1>Search <code>crawling</code></h1>
<p>{TEXT}</p><p data-nosnippet>RESTRICTED</p>
<pre>CODE SAMPLE</pre><script>NOT A SOURCE</script><p>Site owners should verify crawlability.</p>
</div></article>
<devsite-content-footer><div data-nosnippet><p>
Except as otherwise noted, the content of this page is licensed under the
<a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0 License</a>.
</p><p>Last updated 2026-10-10 UTC.</p></div></devsite-content-footer>
</body></html>
"""


class EngineTests(unittest.TestCase):
    def test_fingerprint_normalizes_unicode_and_whitespace(self):
        self.assertEqual(generate_hash(clean_text("Cafe\u0301   SEO")), generate_hash("Café SEO"))
        self.assertNotEqual(generate_hash("Café SEO"), generate_hash("Café Ads"))

    def test_article_keeps_date_and_omits_exclusions(self):
        doc = article(URL,HTML,{})
        self.assertEqual(doc["title"],"Search crawling")
        self.assertEqual(doc["updated_at"],"2026-10-10")
        self.assertIn("verify crawlability",doc["content"])
        for excluded in ("RESTRICTED","CODE SAMPLE","NOT A SOURCE"):
            self.assertNotIn(excluded,doc["content"])
        self.assertGreater(len(doc["chunks"]),1)
        self.assertTrue(all(part in doc["content"] for part in doc["chunks"]))

    def test_policy_changes_disable_source(self):
        for markup, headers in ((HTML.replace("4.0 License","ABC License"),{}),
                                (HTML,{"X-Robots-Tag":"noai"}),
                                (HTML,{"X-Robots-Tag":"max-snippet:120"}),
                                (HTML.replace(URL,URL+"-moved"),{})):
            with self.subTest(headers=headers):
                with self.assertRaises(PolicyExcluded):
                    article(URL,markup,headers)

    def test_chunks_preserve_word_boundary_and_overlap(self):
        text = " ".join(f"word{i}" for i in range(450))
        parts = list(chunk(text,max_chars=150,overlap_words=4))
        self.assertTrue(all(len(part)<=150 and part in text for part in parts))
        self.assertEqual(parts[0].split()[-4:],parts[1].split()[:4])
        self.assertEqual(parts[-1].split()[-1],"word449")

    def test_workflow_oidc_claim_and_path_match(self):
        root = Path(__file__).resolve().parents[1]
        workflow = root / ".github/workflows/seo-refresh.yml"
        edge = (root / "supabase/functions/seo-engine/index.ts").read_text()
        self.assertIn("id-token: write",workflow.read_text())
        self.assertIn(workflow.name+"@refs/heads/main",edge)


if __name__ == "__main__":
    unittest.main()
