# Proposal｜提案 · Personal vocabulary ("I know it")｜个人词汇表（我会了）· 2026-12-09

Status｜状态：code written and tested locally, **not deployed**; waiting for the author's approval.｜代码已在本地写好并测试，未上线，等作者批准。
Note｜说明：the code was written before this proposal (rule: proposal first). Recorded in `docs/learnings.md` L-15.｜先写了代码后补提案，违反了“先提案”的规则，已记入错题本。

## Request｜需求（author, Q30/Q31）
1. "I know it" next to each key word: the word is no longer shown and is saved in the vocabulary as 初步掌握 (initially mastered).
2. A Vocabulary button on the bookshelf.
3. Key words under each transcript line, with several display choices including hidden.

## Change｜改动
| Component | Change | Risk |
|---|---|---|
| C1 backend | New table `vocab_entries` (migration `f6a7b8c9d0e1`, additive only, RL3 respected); new router `/vocab` (K-06) | Low: no existing table or endpoint changes; rollback = previous image (table stays, unused) |
| C2 frontend | Player: "I know it", undo, refill from segments ±6 (`keywords.ts`), transcript key words (4 modes); new `/vocab` page; bookshelf button | Low: if `/vocab` fails the player still shows key words |
| docs | K-06 in `docs/contracts.md` | — |

## Data｜数据
One row per (user, lemma): pos, zh, cefr, status (`known`), book_id (only if the user may open that book; `SET NULL` when the book is deleted), example sentence, timestamps. Deleting a user deletes the rows.

## Tests｜测试
Backend `tests/e2e_vocab.py` 21/21 on a local stack (incl. isolation between users); old unit tests 21/21; frontend unit 16/16; browser run on the local stack (mark → refill → reload → vocabulary page → back to learning; transcript modes; bookshelf button; phone width).

## Deploy｜部署
DB backup → `ops/deploy.sh vocab backend frontend` (T01/T02 before and after, rollback images `pre-vocab`) → check `alembic current` = `f6a7b8c9d0e1` → smoke `/vocab` with the author's account.
