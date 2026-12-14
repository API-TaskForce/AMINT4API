<!-- S5. Maps the free-text names used by the extractors to canonical names, so that code can
merge facts. Built on the concepts of the API Capacity Model (ACM, TFM Sect. 4.3); no example
from any real API. -->

# Canonical Names for API Capacity Facts

Several extractors read different pages of the same API and wrote the same things in different
ways. Below are the distinct strings they used for three fields. Map every string to a
canonical name, so that strings that mean the same thing get the same name.

## RULES

- endpoints: use the form `METHOD /path` with the path as the API reference writes it, without
  the host (for example `POST /v1/things`). If the method is not known, use only the path. Use
  `ALL` for "every endpoint" or "general API requests", `ALL_EXCEPT:<path>` when some endpoints
  are excluded, and `CHANNEL:<name>` for a non-HTTP access channel. If several endpoints are
  named together, keep them in one name joined by ` + `. Map a shortened or partial path to
  the full path when exactly one full path in the list matches it. Map a description of an operation
  (such as "send operation") to the path of that operation when another string in the list
  clearly names it; otherwise keep the description in lower case.
- metrics: a short plural noun in lower case for the unit counted, priced or limited (for
  example `requests`, `items`, `credits`, `mb`). Merge singular and plural forms and
  synonyms ("api calls" and "api requests" are `requests`). Keep a qualifier only when it
  changes what is counted (for example `items of type a` and `items of type b` stay apart).
  A container is not the unit it contains: words such as object, item, record, entry, batch,
  list or element change what is counted, so `widget objects` and `widgets` stay apart, and
  so do `widgets per request` and `widget objects per request`. Likewise, the destinations a
  unit goes to (the addressees or targets named in a request) are not the unit itself.
- contexts: a short snake_case label for the condition, merging synonyms (for example
  `account_not_approved`, `billed_yearly`, `trial`). Use `none` when the string adds no
  condition: a remark on how a limit is shared or counted ("shared between endpoints",
  "counted per account") is not a condition. Use `informational` when it only says that a value is for information (for
  example a price shown in another currency that is not charged).

Return every input string exactly once, as a key.

## INPUT

endpoints:
{endpoints}

metrics:
{metrics}

contexts:
{contexts}

## OUTPUT FORMAT

Return ONLY one JSON object, with no text before or after it:

```json
{
  "endpoints": {"<input string>": "<canonical name>"},
  "metrics": {"<input string>": "<canonical name>"},
  "contexts": {"<input string>": "<canonical name>"}
}
```
