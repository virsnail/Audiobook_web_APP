"""End-to-end test of the vocabulary API (K-06) against a LOCAL stack (never production).

Usage: python e2e_vocab.py <api-base> <second-user-email> <second-user-password>
Needs the local admin login admin@example.com / localtest-admin and a second local user.
"""
import sys
import uuid

import httpx

B, U2, P2 = sys.argv[1], sys.argv[2], sys.argv[3]
c = httpx.Client(base_url=B, timeout=30)
results = []


def check(name, cond, extra=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


def login(email, pw):
    r = c.post("/auth/login", json={"email": email, "password": pw})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


A = login("admin@example.com", "localtest-admin")
U = login(U2, P2)

r = c.get("/vocab"); check("no token -> 401", r.status_code in (401, 403), r.status_code)
r = c.get("/vocab", headers=A); check("empty list", r.status_code == 200 and r.json()["items"] == [], r.text)
body = {"pos": "noun", "zh": "衰退", "cefr": "B2", "book_id": str(uuid.uuid4()), "example": "the US would go into a recession"}
r = c.put("/vocab/Recession", json=body, headers=A)
check("add (lemma lower-cased)", r.status_code == 200 and r.json()["lemma"] == "recession", r.text)
check("unknown book link dropped", r.json()["book_id"] is None and r.json()["book_title"] is None, r.text)
r = c.put("/vocab/recession", json={**body, "zh": "经济衰退", "book_id": None}, headers=A)
check("same word again = update, not duplicate", r.status_code == 200 and r.json()["zh"] == "经济衰退")
r = c.put("/vocab/figure%20out", json={"pos": "phrase", "zh": "弄清楚"}, headers=A); check("phrase accepted", r.status_code == 200, r.text)
r = c.put("/vocab/don%E2%80%99t", json={}, headers=A); check("curly apostrophe normalised", r.status_code == 200 and r.json()["lemma"] == "don't", r.text)
for bad in ("1abc", "a" * 81, "drop%20table;", "%20"):
    r = c.put(f"/vocab/{bad}", json={}, headers=A); check(f"invalid word {bad[:12]!r} -> 400", r.status_code in (400, 404, 405), r.status_code)
r = c.put("/vocab/abc", json={"status": "weird"}, headers=A); check("invalid status -> 400", r.status_code == 400, r.status_code)
r = c.put("/vocab/abc", json={"zh": "x" * 121}, headers=A); check("over-long meaning -> 422", r.status_code == 422, r.status_code)
r = c.get("/vocab", headers=A); j = r.json()
check("list: 3 words, counts", len(j["items"]) == 3 and j["counts"] == {"known": 3}, j)
check("list newest first", j["items"][0]["lemma"] == "don't", [i["lemma"] for i in j["items"]])
r = c.get("/vocab", headers=U); check("other user sees nothing", r.json()["items"] == [], r.text)
r = c.delete("/vocab/recession", headers=U); check("other user delete: no effect", r.status_code == 204)
r = c.get("/vocab", headers=A); check("admin still has 3", len(r.json()["items"]) == 3)
r = c.delete("/vocab/recession", headers=A); check("delete 204", r.status_code == 204)
r = c.delete("/vocab/recession", headers=A); check("delete again 204 (idempotent)", r.status_code == 204)
r = c.get("/vocab", headers=A); check("2 left", [i["lemma"] for i in r.json()["items"]] == ["don't", "figure out"], r.text)
for w in ("figure%20out", "don't"):
    c.delete(f"/vocab/{w}", headers=A)

bad = [n for n, ok in results if not ok]
print(f"{len(results) - len(bad)}/{len(results)} passed")
sys.exit(1 if bad else 0)
