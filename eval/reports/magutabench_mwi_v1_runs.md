# MagutaBench v1.3 (Malawi): runs compared

## K across runs

- `chat-mini-r1`: gpt-4.1-mini (2025-04-14), temperature 0, K in one step, before graph_query replies carried the stored record of each figure they cite
- `chat-mini`: gpt-4.1-mini (2025-04-14), temperature 0, K in one step

| Slice | n | `chat-mini-r1` | `chat-mini` |
|---|---|---|---|
| lookup | 35 | 29/35 (83%) | 29/35 (83%) |
| computation | 52 | 52/52 (100%) | 50/52 (96%) |
| multi hop | 10 | 0/10 (0%) | 4/10 (40%) |
| trap | 26 | 25/26 (96%) | 26/26 (100%) |
| report | 15 | not run | 15/15 (100%) |
| **all** | 138 | 106/123 (86%) | 124/138 (90%) |

| From | To | Paired | Right only in To | Right only in From | p |
|---|---|---|---|---|---|
| `chat-mini-r1` | `chat-mini` | 123 | 7 | 4 | 0.55 |

Cost per answer: `chat-mini-r1` 10,545 tokens, 3.0 s median; `chat-mini` 10,421 tokens, 3.0 s median.
