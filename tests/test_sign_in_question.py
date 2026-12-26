"""The small sum at sign-in: kept and checked on the server, and never a way around the lockout."""
import re

import pytest
from conftest import PW, text


def wrong(b, name, n=1):
    for _ in range(n):
        b.login(name, "wrong password")


def send(b, name, pw=PW, **extra):
    return b.post("/login", {"username": name, "password": pw, **extra}, page="/login")


def fails(con, key):
    row = con.execute("SELECT fails FROM login_guard WHERE key=?", (key,)).fetchone()
    return row[0] if row else 0


def test_asked_only_after_two_wrong_tries(browser, con):
    b = browser()
    wrong(b, "vik")
    assert not b.sum(b.get("/login"))
    wrong(b, "vik")
    page = b.get("/login")
    assert "Asked after wrong passwords" in text(page)
    assert b.sum(page) and send(b, "vik", **b.sum(page)).status_code == 302
    assert not browser(ip="10.0.0.9").sum(browser(ip="10.0.0.9").get("/login"))


def test_the_answer_is_nowhere_in_the_page(browser, app, con):
    app.config["CFG"]["sign_in_question"] = "always"
    b = browser()
    page = b.get("/login")
    known = b.sum(page)
    row = con.execute("SELECT * FROM questions WHERE id=?", (known["question"],)).fetchone()
    assert str(row["answer"]) == known["answer"]
    form = text(page).split("<form")[1].split("</form>")[0]
    assert not re.search(rf"(?<![\w-]){known['answer']}(?![\w-])", re.sub(r'value="[^"]*"|(max|min)length="\d+"', "", form))
    assert known["answer"] not in known["question"] or len(known["question"]) > 20       # the id is random
    assert "answer" not in " ".join(page.headers.getlist("Set-Cookie"))


@pytest.mark.parametrize("name", ["vik", "nobody-here"])
def test_missing_wrong_used_and_expired_answers(browser, con, name):
    """The right password does not help without the right answer, and real and made-up names look the same."""
    b = browser()
    wrong(b, name, 2)
    key = f"u:{name}"
    r = send(b, name)
    assert r.status_code == 401 and "Answer the question" in text(r) and b.sum(r) and fails(con, key) == 2           # missing: not a try
    good = b.sum(r)
    r = send(b, name, **{**good, "answer": "99"})
    assert r.status_code == 401 and "not right" in text(r) and fails(con, key) == 3                                  # wrong: a try
    r = send(b, name, **good)
    assert r.status_code == 401 and "Answer the question" in text(r) and fails(con, key) == 3                        # used
    good = b.sum(r)
    con.execute("UPDATE questions SET made_at=made_at-301")
    con.commit()
    assert "Answer the question" in text(send(b, name, **good))                                                      # expired
    other = browser(ip="10.0.0.77")
    assert "Answer the question" in text(send(other, name, **b.sum(b.get("/login"))))                                # someone else's question
    for odd in ("", " ", "abc", "-1", "\u0661\u0662", "1e1", "9" * 50, "12 or 1=1"):
        assert send(browser(ip="10.0.0.78"), name, **{**b.sum(b.get("/login")), "answer": odd}).status_code in (401, 429), odd
    log = [tuple(r) for r in con.execute("SELECT event,detail FROM activity WHERE path='/login' AND method='POST'")]
    assert ("Sign-in failed", "Wrong answer to the question") in log and not any("99" in (d or "") for _, d in log)


def test_a_direct_request_gets_no_further(browser, con):
    """Sent without opening the page or with made-up ids, the password is never looked at."""
    b = browser()
    token = b.token("/login")
    b.post("/login", {"username": "vik", "password": "no"}, token=token)
    b.post("/login", {"username": "vik", "password": "no"}, token=token)
    for extra in ({}, {"question": "x", "answer": "5"}, {"question": "' OR 1=1 --", "answer": "5"}, {"answer": "5"}):
        for _ in range(3):
            assert b.post("/login", {"username": "vik", "password": PW, **extra}, token=token).status_code == 401
    assert fails(con, "u:vik") == 2 and not con.execute("SELECT 1 FROM sessions").fetchone()


def test_five_wrong_tries_still_lock(browser, app):
    b = browser()
    wrong(b, "vik", 5)                                          # with every sum solved
    r = b.login("vik")
    assert r.status_code == 429 and "Wait 5 minutes" in text(r) and "What is" not in text(r)
    b = browser(ip="10.0.0.50")
    wrong(b, "mona", 2)
    for _ in range(3):
        send(b, "mona", **{**b.sum(b.get("/login")), "answer": "99"})
    assert b.login("mona").status_code == 429                   # wrong sums count as well
    app.config["CFG"]["sign_in_question"] = "off"
    b = browser(ip="10.0.0.51")
    wrong(b, "rita", 5)
    assert b.login("rita").status_code == 429


def test_always_and_off(browser, app):
    boss = browser("boss")
    save = {"password_min": "8", "sign_in_question": "always"}
    assert "Saved" in text(boss.post("/users/sign-in-rules", save, follow=True))
    b = browser()
    assert "Asked at every sign-in" in text(b.get("/login"))
    assert b.sum(b.get("/login")) and "Answer the question" in text(send(b, "vik")) and b.login("vik").status_code == 302
    assert boss.post("/users/sign-in-rules", {**save, "sign_in_question": "maybe"}).status_code == 400
    boss.post("/users/sign-in-rules", {**save, "sign_in_question": "off"})
    b = browser(ip="10.0.0.60")
    wrong(b, "vik", 3)
    assert not b.sum(b.get("/login")) and "question: after_failures → always" in text(boss.get("/notifications?show=users"))


@pytest.mark.parametrize("setting", ["after_failures", "always"])
def test_a_new_user_can_choose_a_password_while_the_sum_is_due(browser, app, con, setting):
    app.config["CFG"]["sign_in_question"] = setting
    page = text(browser("boss").post("/users", {"full_name": "New Person", "username": "newbie", "role": "viewer"}, follow=True))
    once = re.search(r"<code>([^<]+)</code>", page)[1]
    b = browser(ip="10.0.0.70")
    wrong(b, "somebody")
    wrong(b, "else.entirely")
    assert b.sum(b.get("/login")) and b.login("newbie", once).status_code == 302
    assert b.get("/overview").location.endswith("/password")
    r = b.post("/password", {"old": once, "new": "river-stone-88", "again": "river-stone-88"})
    assert r.status_code == 302 and b.get("/overview").status_code == 200
    assert browser(ip="10.0.0.71").login("newbie", "river-stone-88").status_code == 302


@pytest.mark.parametrize("setting", ["after_failures", "always"])
def test_changing_a_password_asks_no_sum_but_still_locks(browser, app, con, setting):
    app.config["CFG"]["sign_in_question"] = setting
    b, new = browser("vik"), {"new": "river-stone-88", "again": "river-stone-88"}
    for n in range(1, 4):
        assert "current password is wrong" in text(b.post("/password", {"old": "wrong password", **new})) and fails(con, "u:vik") == n
    assert b.post("/password", {"old": PW, **new}).status_code == 302           # right after three mistakes
    for _ in range(5):
        b.post("/password", {"old": "wrong password", **new})
    assert "Too many wrong attempts" in text(b.post("/password", {"old": "river-stone-88", **new}))
    assert browser(ip="10.0.0.72").login("vik", "river-stone-88").status_code == 429
