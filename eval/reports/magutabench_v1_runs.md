# MagutaBench v1.1: runs compared

## K across runs

- `chat-mini-r1`: gpt-4.1-mini (2025-04-14), temperature 0, Maguta before the PR #18 fixes
- `chat-mini`: gpt-4.1-mini (2025-04-14), temperature 0
- `chat-miniv2`: gpt-6-sol (2026-09-22), its default temperature (it refuses 0), reasoning on, through the Responses API
- `ablation-v1`: gpt-4.1-mini (2025-04-14), temperature 0, after the red team PR #26: K full and K without graph traversal, planner or verifier

| Slice | n | `chat-mini-r1` | `chat-mini` | `chat-miniv2` | `ablation-v1` |
|---|---|---|---|---|---|
| lookup | 35 | 31/35 (89%) | 30/35 (86%) | 34/35 (97%) | 32/35 (91%) |
| computation | 25 | 22/25 (88%) | 25/25 (100%) | 25/25 (100%) | 25/25 (100%) |
| multi hop | 30 | 10/30 (33%) | 11/30 (37%) | 29/30 (97%) | 11/30 (37%) |
| trap | 30 | 28/30 (93%) | 30/30 (100%) | 29/30 (97%) | 28/30 (93%) |
| report | 15 | 7/15 (47%) | 14/15 (93%) | 14/15 (93%) | 14/15 (93%) |
| **all** | 135 | 98/135 (73%) | 110/135 (81%) | 131/135 (97%) | 110/135 (81%) |

| From | To | Paired | Right only in To | Right only in From | p |
|---|---|---|---|---|---|
| `chat-mini-r1` | `chat-mini` | 135 | 18 | 6 | 0.023 |
| `chat-mini` | `chat-miniv2` | 135 | 23 | 2 | 1.9e-05 |
| `chat-miniv2` | `ablation-v1` | 135 | 2 | 23 | 1.9e-05 |

Cost per answer: `chat-mini-r1` 18,504 tokens, 20.7 s median; `chat-mini` 18,797 tokens, 9.2 s median; `chat-miniv2` 10,506 tokens, 9.8 s median; `ablation-v1` 18,402 tokens, 15.9 s median.

## B1 across runs

- `chat-mini`: gpt-4.1-mini (2025-04-14), temperature 0
- `chat-miniv2`: gpt-6-sol (2026-09-22), its default temperature (it refuses 0), reasoning on, through the Responses API

| Slice | n | `chat-mini` | `chat-miniv2` |
|---|---|---|---|
| lookup | 35 | 35/35 (100%) | 35/35 (100%) |
| computation | 25 | 25/25 (100%) | 25/25 (100%) |
| multi hop | 30 | 0/30 (0%) | 1/30 (3%) |
| trap | 30 | 16/30 (53%) | 23/30 (77%) |
| report | 15 | 8/15 (53%) | 9/15 (60%) |
| **all** | 135 | 84/135 (62%) | 93/135 (69%) |

| From | To | Paired | Right only in To | Right only in From | p |
|---|---|---|---|---|---|
| `chat-mini` | `chat-miniv2` | 135 | 9 | 0 | 0.0039 |

Cost per answer: `chat-mini` 1,561 tokens, 4.1 s median; `chat-miniv2` 1,586 tokens, 10.7 s median.

## B0 across runs

- `chat-mini`: gpt-4.1-mini (2025-04-14), temperature 0
- `chat-miniv2`: gpt-6-sol (2026-09-22), its default temperature (it refuses 0), reasoning on, through the Responses API

| Slice | n | `chat-mini` | `chat-miniv2` |
|---|---|---|---|
| lookup | 35 | 25/35 (71%) | 14/35 (40%) |
| computation | 25 | 0/25 (0%) | 0/25 (0%) |
| multi hop | 30 | 2/30 (7%) | 0/30 (0%) |
| trap | 30 | 4/30 (13%) | 14/30 (47%) |
| report | 15 | 0/15 (0%) | 0/15 (0%) |
| **all** | 135 | 31/135 (23%) | 28/135 (21%) |

| From | To | Paired | Right only in To | Right only in From | p |
|---|---|---|---|---|---|
| `chat-mini` | `chat-miniv2` | 135 | 12 | 15 | 0.7 |

Cost per answer: `chat-mini` 103 tokens, 1.7 s median; `chat-miniv2` 281 tokens, 3.2 s median.
