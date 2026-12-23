"""Ad-hoc verification for firecrawl_search_scrape.py"""
import sys
sys.path.insert(0, '/home/fred9303/.hermes/scripts')
import firecrawl_search_scrape as fss

# 1. _resolve_ddg_url handles redirect URLs
test_url = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fgithub.com%2FFareedKhan%2Ddev%2Fkimi%2Dk3%2Din%2Dc&rut=abc"
resolved = fss._resolve_ddg_url(test_url)
assert resolved.startswith("https://github.com"), f"FAIL: {resolved}"
print("PASS: _resolve_ddg_url resolves DDG redirect")

# 2. _resolve_ddg_url preserves https
assert fss._resolve_ddg_url("https://example.com") == "https://example.com"
print("PASS: _resolve_ddg_url preserves https URLs")

# 3. _resolve_ddg_url adds https to // URLs
assert fss._resolve_ddg_url("//example.com").startswith("https://")
print("PASS: _resolve_ddg_url adds https to // URLs")

# 4. ddg_search returns required keys
results = fss.ddg_search("Kimi K3", limit=2)
assert isinstance(results, list) and len(results) > 0
for r in results:
    assert "url" in r and "title" in r and "description" in r
print(f"PASS: ddg_search returned {len(results)} results")

# 5. scrape_page works on real page
content = fss.scrape_page("https://example.com", max_chars=500)
assert isinstance(content, str) and len(content) > 0
print(f"PASS: scrape_page returned {len(content)} chars")

print("\nAll checks passed.")