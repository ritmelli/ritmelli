import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "installer" / "choices.iss").read_text(encoding="utf-8-sig")
LINK = "https://github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md"
CONTACT = {
    "pt": f"[o e-mail que está na política de privacidade]({LINK})",
    "en": f"[the e-mail in the privacy policy]({LINK}#ritmelli-privacy-policy)",
}
HALVES = (ROOT / "PRIVACIDADE.md").read_text(encoding="utf-8").split("\n---\n")
POLICY = dict(zip(CONTACT, HALVES, strict=True))


def on_the_page(language: str) -> list[str]:
    """The titles, each after a #, and the paragraphs of the page, in order."""
    script = re.sub(r" \\\n +", " ", PAGE)
    said = dict(re.findall(rf"^{language}\.(\w+)=(.+)$", script, re.MULTILINE))
    [sections] = re.findall(r'^#define PolicySections "(.+)"$', script, re.MULTILINE)
    texts = [f"# {said[f'{s}Title']}%n{said[f'{s}Text']}" for s in sections.split(";")]
    return [line.rstrip() for line in "%n".join(texts).split("%n")]


def in_the_policy(language: str) -> list[str]:
    """The same of the policy, without Markdown, each web link as its address, and the
    link to the policy in place of the e-mail of the contact."""
    text = POLICY[language].replace("[English below](#ritmelli-privacy-policy)", "")
    text = re.sub(r"\[[^]]+\]\(mailto:[^)]+\)", CONTACT[language], text)
    text = re.sub(r"\[([^]]+)\]\(#[^)]+\)", r"\1", text)
    text = re.sub(r"\[([^]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*|`", "", text)
    text = re.sub(r"^#+", "#", text, flags=re.MULTILINE)
    return [" ".join(p.split()) for p in re.split(r"\n\n+|\n(?=- )", text)]


@pytest.mark.parametrize("language", CONTACT)
def test_the_page_says_the_whole_policy(language: str) -> None:
    assert on_the_page(language) == in_the_policy(language)


@pytest.mark.parametrize("language", CONTACT)
def test_the_policy_names_what_the_app_shows(language: str) -> None:
    policy = " ".join(POLICY[language].split())
    for name in ("devices.button", "shelf.open_youtube"):
        texts = ROOT / "ui" / "src" / "pieces" / name.split(".")[0] / "texts.toml"
        shown = tomllib.loads(texts.read_text(encoding="utf-8"))[name][language]
        assert f"**{shown}**" in policy


def test_the_page_holds_no_e_mail() -> None:
    assert "@" not in PAGE
