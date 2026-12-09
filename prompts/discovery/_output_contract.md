---

## TOOLS

You have a web search tool. Use it to find the pages. Search as many times as
you need, within the limit you are given. Only return URLs that you found in
the search results or that are linked from them on the provider's own domains.
Do NOT invent URLs and do NOT build URLs by guessing their path.

## INPUT

- API name: {api_name}
- Reference URL: {seed_url}
- Official domains: {domains}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it, in this form:

```json
{
  "api_name": "<string>",
  "sources": [
    {
      "url": "<string>",
      "categories": ["<one or more of: {categories}>"],
      "reason": "<what information this page is expected to contain>",
      "confidence": <number between 0 and 1>
    }
  ]
}
```

Rules:
- `categories` lists every category the page is relevant for. A page may have several.
- Use only the categories listed above.
- If you find no sources, return `"sources": []`.
