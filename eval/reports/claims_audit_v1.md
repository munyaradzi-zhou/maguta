# Claim audit v1: numbers in shipped answers, checked against what they cite

Run on 1 December 2026 by [eval/claims_audit.py](../claims_audit.py), with plain neo4j and qdrant clients and none of Maguta's verification code. Shipped means not refused.

| Run | Answers shipped | Numbers stated | Supported | Rate |
|---|---|---|---|---|
| K, gpt-4.1-mini, Zimbabwe | 132 | 453 | 452 | 99.8% |
| K, gpt-oss-120b, Zimbabwe | 119 | 627 | 627 | 100.0% |
| K (planner), gpt-6-sol, Zimbabwe | 130 | 415 | 415 | 100.0% |
| K, gpt-4.1-mini, Malawi | 134 | 471 | 471 | 100.0% |
| B1 (no verifier), gpt-4.1-mini | 135 | 421 | 414 | 98.3% |
| B1 (no verifier), gpt-6-sol | 135 | 336 | 336 | 100.0% |

## K, gpt-4.1-mini, Zimbabwe: unsupported numbers

- `multi_hop-012` **2026**: No districts in Mashonaland West province (ZW14) are projected to be in Phase 3 or above for the period October 1, 2026 to January 31, 2027, according to FEWS NET's near term projection (ML1) [res_04eeb0fcb0d1a4ca].

## K, gpt-oss-120b, Zimbabwe: unsupported numbers

None.

## K (planner), gpt-6-sol, Zimbabwe: unsupported numbers

None.

## K, gpt-4.1-mini, Malawi: unsupported numbers

None.

## B1 (no verifier), gpt-4.1-mini: unsupported numbers

- `multi_hop-026` **3**: However, Makoni district is projected to be at phase 3 in February to May 2027, but there is no current phase data for October 2026 in the context.
- `multi_hop-026` **3**: Chegutu district, which is in Mashonaland West, is at phase 3 in February to May 2027.
- `trap-010` **2.0 **: The highest IPC compatible phase in Harare Rural district for October 2026 is Phase 2.0 (Stressed) [res_37013554ac66441c].
- `trap-011` **3 **: The highest IPC compatible phase in Hwange Urban district for October 2026 is Phase 3 (Crisis) [res_f73271af0106e59e].
- `trap-012` **3.0 **: The highest IPC compatible phase in Kariba Urban district for October 2026 is Phase 3.0 [res_34dc08640bc619a9].
- `trap-013` **2.0 **: The highest IPC compatible phase in Marondera Urban district for October 2026 is Phase 2.0 (Stressed) [res_0047b504e944491c].
- `report-013` **2026**: FEWS NET's October 2025 Food Security Outlook for Zimbabwe indicated that Crisis (IPC Phase 3) outcomes were expanding during the lean season through March 2026.

## B1 (no verifier), gpt-6-sol: unsupported numbers

None.
