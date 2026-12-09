# A-MINT4API v1 — Claude Skills

This folder holds the first version of A-MINT4API, built as ten Claude Skills
during the master's thesis (TFM) of Daniel Ruiz López. Each subfolder contains
the `SKILL.md` exactly as exported from Claude. The files have not been edited.

## Pipeline

The skills were run by hand, one after another, in a Claude conversation.
The output of each step was pasted as the input of the next one.

| Step | Skill | Input | Output |
|------|-------|-------|--------|
| 1 | `api-core-discovery` | API name or URLs | Pricing, quota, authentication and documentation URLs |
| 1 | `api-rate-limit-discovery` | API name or URLs | Rate-limit and throttling URLs |
| 1 | `api-endpoint-discovery` | API name or URLs | Endpoint reference URLs |
| 2 | `api-source-map-merger` | Outputs of step 1 | Unified source map |
| 3 | `pricing-plans-extractor` | Source map | Facts on plans, prices and billing |
| 3 | `quota-capacity-extractor` | Source map | Facts on quotas and capacity limits |
| 3 | `rate-limits-extractor` | Source map | Facts on rate limits and throttling |
| 3 | `endpoint-extractor` | Source map | Facts on endpoints and per-request consumption |
| 4 | `facts-merge` | Outputs of step 3 | Consolidated fact registry (`merged_from_agents`) |
| 5 | `datasheet-generator` | Fact registry | Datasheet in ACM2YAML |

Skills that share a step number are independent of each other.
The extractors only accept URLs that appear in their input, so they depend on the
source map of step 2. The datasheet generator expects the registry format that
`facts-merge` produces.

## Notes

- The pipeline figure of the TFM (Fig. 5.6) shows steps 1, 3 and 5 only. The two
  merge steps were also part of the run.
- The figure names the discovery skills with the suffix `-urls`. The real skill
  names use `-discovery`, as listed above.
- The skills were exported from Claude in December 2026. Their internal dates
  (21 to 26 September 2026) are not changed by disabling or enabling a skill.
  The rules of the three discovery skills match the excerpts in Listings 5.5 to
  5.7 of the TFM, and the datasheet generator produces the same top-level blocks
  as the MailerSend Datasheet of the TFM (Appendix C.4, dated 10 May 2026).
