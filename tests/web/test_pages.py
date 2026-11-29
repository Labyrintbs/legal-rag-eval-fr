"""The demo pages (step 0f, part 4): served with their security headers, an English text for every French one, and
example questions that are real dev questions."""

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi import Request
from fastapi.testclient import TestClient

from legalrag.evaluation import gold
from legalrag.web import app as web
from legalrag.web import examples, warm

STATIC = Path(web.__file__).parent / "static"
ROOT = Path(__file__).parents[2]
PAGES = ("index.html", "method.html", "data.html", "privacy.html", "history.html")


def client(**kwargs):
    return TestClient(web.create_app(None, None, **kwargs))


def test_the_pages_and_their_files_are_served_with_security_headers():
    c = client()
    for path, marker in (("/", "Posez une question"), ("/method", "ce que nous avons mesuré"), ("/data", "Les données"), ("/privacy", "Qui est responsable"), ("/history", "Historique de vos questions"),
                         ("/static/app.js", "use strict"), ("/static/history.js", "use strict"), ("/static/mail.js", "use strict"),("/static/texts_en.js", "const EN"), ("/static/style.css", "--accent")):
        reply = c.get(path)
        assert reply.status_code == 200 and marker in reply.text, path
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert "default-src 'self'" in reply.headers["content-security-policy"]
    assert c.get("/static/missing.js").status_code == 404


def test_the_api_documentation_is_off_unless_asked_for_and_then_keeps_its_own_page_without_the_strict_policy():
    c = client()
    assert c.get("/api/docs").status_code == 404 and c.get("/api/openapi.json").status_code == 404  # public: no map of the API
    assert "content-security-policy" in c.get("/api/docs").headers  # an error page has the headers like any other
    development = TestClient(web.create_app(None, None, docs=True))
    assert development.get("/api/docs").status_code == 200 and "content-security-policy" not in development.get("/api/docs").headers
    assert "content-security-policy" in development.get("/").headers  # the pages keep theirs


def test_pages_are_revalidated_the_health_is_never_kept_and_the_examples_for_five_minutes():
    c = client(examples=[])
    assert c.get("/").headers["cache-control"] == "no-cache" and c.get("/static/app.js").headers["cache-control"] == "no-cache"
    assert c.get("/examples").headers["cache-control"] == "public, max-age=300"
    health = Request({"type": "http", "method": "GET", "path": "/health", "query_string": b"", "headers": [], "server": ("test", 80),
                      "scheme": "http"})  # the route needs a database: the rule is checked on its own
    assert web.cache_control(health) == "no-store"
    assert c.post("/ask", json={}).headers["cache-control"] == "no-store"


def test_the_links_of_a_reply_are_written_only_when_they_are_https():
    source = script()
    assert source.count("href:") == 1 and r"/^https:\/\//.test(url)" in source  # the one place that writes a link checks the scheme


def test_the_examples_route_sends_the_given_examples_or_an_empty_list():
    assert client().get("/examples").json() == []
    given = [{"question": "Quelle durée ?", "label": {"fr": "Durée", "en": "Duration"}}]
    assert client(examples=given).get("/examples").json() == given


SCRIPT_FILES = ("history.js", "mail.js", "app.js")  # in the order the pages load them


def script() -> str:
    return "\n".join((STATIC / name).read_text() for name in SCRIPT_FILES)


def test_every_element_the_script_looks_for_exists_in_a_page():
    ids = set(re.findall(r'getElementById\("([\w-]+)"\)', script()))
    page_ids = set().union(*(set(re.findall(r'\bid="([\w-]+)"', (STATIC / page).read_text())) for page in PAGES))
    assert ids and not ids - page_ids, ids - page_ids


def test_every_message_the_script_uses_exists_in_both_languages():
    source = script()
    table = source.split("const T = {")[1].split("\n};")[0]
    french, english = table.split("  en: {")
    known_fr, known_en = message_keys(french.split("fr: {")[1]), message_keys(english)
    used = set(re.findall(r'\bt\(\s*"(\w+)"', source))
    used |= {key for pair in re.findall(r'\bt\([^)"`]*\?\s*"(\w+)"\s*:\s*"(\w+)"', source) for key in pair}
    used |= {f"pii_{kind}" for kind in ("email", "phone", "iban", "card", "nir", "birth")}  # t(`pii_${kind}`) and t(`src_${kind}`)
    used |= {f"src_{kind}" for kind in ("ct", "gdpr", "none")}
    used |= {"wrong_answer", "wrong_citation", "missing_article", "other"}  # the kinds of the vote menu, written with t(k)
    assert len(used) > 30
    assert not used - known_fr, used - known_fr
    assert not used - known_en, used - known_en


def test_the_script_has_no_way_to_write_text_from_the_server_as_html():
    source = script()
    assert source.count(".innerHTML") == 2  # applyLanguage only: the French text of the page and the English text, both ours
    for sink in ("insertAdjacentHTML", "outerHTML", "document.write", "eval(", "new Function", "javascript:", "srcdoc"):
        assert sink not in source, sink


def test_every_fetch_of_the_script_goes_to_a_route_that_exists():
    urls = set(re.findall(r'fetch\("(/[\w-]+)"', script()))
    routes = {route.path for route in web.create_app(None, None).routes}
    assert urls == {"/ask", "/feedback", "/translate-answer", "/examples"} and urls <= routes


def test_every_internal_link_of_every_page_leads_to_a_page_that_exists():
    c = client()
    links = set()
    for page in PAGES:
        links |= set(re.findall(r'href="(/[^"#?]*)"', (STATIC / page).read_text()))
    assert {"/", "/method", "/data", "/privacy", "/history", "/static/style.css"} <= links
    for link in sorted(links):
        assert c.get(link).status_code == 200, link


def test_every_page_has_one_main_heading_a_language_a_viewport_and_the_scripts_in_order():
    for page in PAGES:
        html = (STATIC / page).read_text()
        assert html.count("<h1") == 1 and '<html lang="fr">' in html and 'name="viewport"' in html, page
        order = [html.index(f"/static/{name}") for name in ("texts_en.js", *SCRIPT_FILES)]
        assert order == sorted(order), page  # the English texts and the helper files come before the script that calls them
        for link in ('href="/"', 'href="/history"', 'href="/method"', 'href="/data"', 'href="/privacy"'):
            assert link in html or link == f'href="/{page.removesuffix(".html")}"', (page, link)  # a page need not link to itself


def test_the_translation_button_asks_for_a_translation_only_when_pressed():
    html, source = (STATIC / "index.html").read_text(), script()
    assert 'id="translate"' in html and 'id="english"' in html and 'data-i18n="tr_button"' in html
    assert 'ask(question, true)' in source and "translate = false" in source  # the plain form never translates


def test_the_contact_address_is_not_written_in_any_page_or_script_but_the_pages_carry_the_parts_to_build_it():
    for page in PAGES:
        html = (STATIC / page).read_text()
        assert "labyrintbs@gmail.com" not in html and "mailto:" not in html, page
        assert 'class="mail"' in html and 'data-user="labyrintbs"' in html and 'data-host="gmail.com"' in html, page
        assert "Hongming Fang" in html and "linkedin.com/in/hongming-fang" in html, page  # the author line of the footer
    assert "labyrintbs@gmail.com" not in script()


def test_the_pages_use_no_inline_script_or_style_that_the_policy_would_block():
    for page in PAGES:
        html = (STATIC / page).read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)", html) and "<style" not in html and " style=" not in html, page
        assert not re.search(r"\son\w+=", html), page


def english_keys() -> set[str]:
    block = (STATIC / "texts_en.js").read_text().split("const EN = {")[1].split("\n};")[0]
    return set(re.findall(r'(\w+): "', block))


def test_every_french_text_of_the_pages_has_an_english_one():
    english = english_keys()
    for page in PAGES:
        html = (STATIC / page).read_text()
        keys = set(re.findall(r'data-i18n(?:-placeholder|-content|-aria)?="(\w+)"', html))
        assert keys and not keys - english, (page, keys - english)


def test_the_privacy_page_names_the_model_provider_and_the_country_of_the_server_in_both_languages():
    french, english = (STATIC / "privacy.html").read_text(), (STATIC / "texts_en.js").read_text()
    for needle in ("Scaleway", "Royaume-Uni", "décision d'adéquation", "version préliminaire"):
        assert needle in french, needle
    for needle in ("Scaleway", "United Kingdom", "adequacy decision", "preview version"):
        assert needle in english, needle
    assert "(DeepSeek)" not in french and "(DeepSeek)" not in english  # the model's company no longer receives the question


def test_the_menu_wraps_on_a_phone_instead_of_running_off_the_screen():
    css = (STATIC / "style.css").read_text()
    phone = css.split("@media (max-width: 640px) {")[1]
    assert ".top nav { flex-wrap: wrap;" in phone and ".top nav a { white-space: nowrap;" in phone
    assert ".lang { display: inline-flex;" in phone  # FR and EN stay side by side


def test_after_an_answer_a_button_empties_the_box_and_the_last_question_is_selected_when_the_box_gets_focus():
    source = (STATIC / "app.js").read_text()
    assert source.count('new_question: "') == 2 and 'text: t("new_question")' in source  # one text per language, under every answer
    new = source.split("function startNewQuestion() {")[1].split("\n}")[0]
    assert 'box.value = "";' in new and ".focus(" in new and "scrollIntoView" in new
    assert 'box.addEventListener("focus"' in source and "box.value === last.original" in source  # a draft is not selected


def test_a_written_answer_says_that_an_ai_wrote_it():
    source = (STATIC / "app.js").read_text()
    assert source.count('ai_note: "') == 2 and source.count('text: t("ai_note")') == 1  # one text per language, shown on every answer card


def message_keys(text: str) -> set[str]:
    """The keys of a table of messages: a name at the start of a line or after a comma, not a word before a colon in a text."""
    return set(re.findall(r'(?:^\s+|", )(\w+): "', text, re.MULTILINE))


def test_both_message_tables_hold_the_same_messages():
    source = (STATIC / "app.js").read_text()
    table = source.split("const T = {")[1].split("\n};")[0]
    french, english = table.split("  en: {")
    assert message_keys(french.split("fr: {")[1]) == message_keys(english) and len(message_keys(english)) > 20


def test_the_example_file_holds_real_dev_questions_with_both_labels():
    found = examples.load()
    dev = {q.question for q in gold.load_gold(ROOT / "eval/gold.jsonl") if q.split == "dev" and q.lang == "fr"}
    assert 4 <= len(found) <= 12
    assert all(e["source"] in examples.SOURCES and e["label"]["fr"] and e["label"]["en"] and e["question_en"] for e in found)
    not_dev = {e["question"] for e in found if e["question"] not in dev}
    assert not_dev == {  # the questions tried with the real model for the page (scripts/answers/stress_questions.py --only cards)
        "Un salarié démissionne : quel préavis doit-il respecter ?", "Quelle est la durée du préavis en cas de licenciement ?",
        "Comment fonctionne la rupture conventionnelle ?", "Que dit l'article L1221-13 du Code du travail ?",
        "Combien de temps peut-on conserver le CV d'un candidat qui n'a pas été retenu ?"}
    assert len({e["question"] for e in found}) == len(found)
    assert warm.load_questions(examples.EXAMPLES_FILE) == [e["question"] for e in found]


def test_an_example_entry_may_be_plain_text(tmp_path):
    path = tmp_path / "e.yaml"
    path.write_text("questions:\n  - Quelle durée ?\n")
    assert examples.load(path) == [{"question": "Quelle durée ?", "source": "none", "question_en": None,
                                    "label": {"fr": "Quelle durée ?", "en": "Quelle durée ?"}}]
