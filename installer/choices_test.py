import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAIL = r"\[([\w.+-]+@[\w.-]+)\]\(mailto:\1\)"
ADDRESS = r"(?i)[@\ufffd]|%40|&#|&commat|mailto|[(\[]\s*at\s*[)\]]"
HIDDEN = "not shown: an @, a contact in a form this test does not know, or broken UTF-8"
VOICES = r'App + "\..\voices.iss"'
SETUP = ROOT / "installer" / "ritmelli.iss"


def read(file: Path, contacts: int) -> list[str]:
    """The parts of a file between its --- lines, with {contact} in place of each one.
    A failed test shows what it compares, so no address leaves here: a part with one in
    any other form, or with another number of contacts, comes as HIDDEN."""
    parts = file.read_text(encoding="utf-8-sig", errors="replace").split("\n---\n")
    masked = [re.subn(MAIL, "{contact}", part) for part in parts]
    return [HIDDEN if n != contacts or re.search(ADDRESS, p) else p for p, n in masked]


def whole(file: Path) -> str:
    """The text of a file of the setup and of each one it includes. Nothing compares a
    HIDDEN part, so a file with one fails, and shows only its name. voices.iss is not
    read: the build writes it, and the repository does not have it."""
    parts = read(file, contacts=0)
    if HIDDEN in parts:
        pytest.fail(f"{file.name}: {HIDDEN}", pytrace=False)
    text = "\n".join(parts)
    included = re.findall(r"(?i)#[ \t]*(?:include\b|\+)[ \t]*(.*)", text)
    others = [file.with_name(name.strip('"')) for name in included if name != VOICES]
    return "\n".join([text, *map(whole, others)])


[PAGE] = read(ROOT / "installer" / "choices.iss", contacts=0)
LINK = "https://github.com/ritmelli/ritmelli/blob/main/PRIVACIDADE.md"
CONTACT = {
    "pt": f"[o e-mail que está na política de privacidade]({LINK})",
    "en": f"[the e-mail in the privacy policy]({LINK}#ritmelli-privacy-policy)",
}
HALVES = read(ROOT / "PRIVACIDADE.md", contacts=1)
POLICY = dict(zip(CONTACT, HALVES, strict=True))


def on_the_page(language: str, setup: Path = SETUP) -> list[str]:
    """The titles, each after a #, and the paragraphs of the page, in order. In Inno, a
    line that ends in a backslash takes the next one, a comment too, and the last of two
    messages wins, also one with no language: here, each is an error."""
    text = whole(setup)
    assert not re.findall(r"^\s*(?:;|//).*\s\\$|^.*\s\\\n(?! )", text, re.MULTILINE)
    script = re.sub(r" \\\n +", " ", text)
    said = dict(re.findall(rf"^{language}\.(\w+)=(.+)$", script, re.MULTILINE))
    [sections] = re.findall(r'^#define PolicySections "(.+)"$', script, re.MULTILINE)
    texts = [f"# {said[f'{s}Title']}%n{said[f'{s}Text']}" for s in sections.split(";")]
    names = [f"{s}{part}" for s in sections.split(";") for part in ("Title", "Text")]
    names += ["PolicySections", "PrivacyTitle", "PrivacyDescription"]
    name = rf"(?im)^\s*(?:{language}\.|#.*\s)?({'|'.join(names)})\b"
    assert sorted(re.findall(name, script)) == sorted(names)
    return [line.rstrip() for line in "%n".join(texts).split("%n")]


def in_the_policy(language: str) -> list[str]:
    """The same of the policy, without the Markdown, each link as its address, and the
    link to the policy in place of the e-mail of the contact."""
    text = POLICY[language].replace("[English below](#ritmelli-privacy-policy)", "")
    text = text.replace("{contact}", CONTACT[language])
    text = re.sub(r"\[([^]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    text = re.sub(r"\*\*|`", "", text)
    text = re.sub(r"^#+", "#", text, flags=re.MULTILINE)
    return [" ".join(p.split()) for p in re.split(r"\n\n+|\n(?=- )", text)]


@pytest.mark.parametrize("language", CONTACT)
def test_the_page_says_the_whole_policy(language: str) -> None:
    assert on_the_page(language) == in_the_policy(language)
    assert max("".join(on_the_page(language))) < "\u8000", "RTF shows this letter wrong"


@pytest.mark.parametrize("language", CONTACT)
def test_the_policy_names_what_the_app_shows(language: str) -> None:
    policy = " ".join(POLICY[language].split())
    for name in ("devices.button", "shelf.open_youtube"):
        texts = ROOT / "ui" / "src" / "pieces" / name.split(".")[0] / "texts.toml"
        shown = tomllib.loads(texts.read_text(encoding="utf-8"))[name][language]
        assert f"**{shown}**" in policy


def test_an_e_mail_in_the_setup_hides_no_message(tmp_path: Path) -> None:
    assert "@" not in PAGE
    setup, mudos, more = (tmp_path / f"{n}.iss" for n in ("ritmelli", "mudos", "more"))
    setup.write_text(
        f'#include {VOICES}\n#include "mudos.iss"\n#define PolicySections "A"\n'
        "en.PrivacyTitle=T\nen.PrivacyDescription=D\nen.ATitle=B\nen.AText=C\n"
    )
    mudos.write_text('#+ "more.iss"\n')
    more.write_text("")
    assert on_the_page("en", setup) == ["# B", "C"]
    for file in (mudos, more):
        before = file.read_text("utf-8")
        file.write_text(f"en.AText=Write to us.\n{before}", encoding="utf-8-sig")
        with pytest.raises(AssertionError, match="AText"):
            on_the_page("en", setup)
        file.write_text(f"en.AText=Write to Ana@d.example.\n{before}")
        with pytest.raises(pytest.fail.Exception) as failed:
            on_the_page("en", setup)
        assert failed.value.msg == f"{file.name}: {HIDDEN}"
        assert not failed.value.pytrace
        file.write_text(before)


def test_no_address_leaves_the_file(tmp_path: Path) -> None:
    mail = "[Ana.b+c@d-e.example](mailto:Ana.b+c@d-e.example)"
    other = [
        "Ana@d.example",
        "[Ana@d.example](MAILTO:Ana@d.example)",
        "[only to delete: Ana@d.example](mailto:Ana@d.example)",
        "[Ana@d.example](mailto:ana@d.example)",
        "[Ana@d.\nexample](mailto:Ana@d.example)",
        f"{mail} {mail}",
        f"{mail} Ana@d",
        f"{mail} Ana%40d",
        f"{mail} Ana&#64;d",
        f"{mail} Ana&commat;d",
        f"{mail} Ana (AT) d",
        f"{mail} mailto:Ana",
        f"{mail} \xe7",
        "no contact",
    ]
    file = tmp_path / "policy.md"
    file.write_bytes("\n---\n".join([f"Write to\n{mail}.", *other]).encode("latin-1"))
    assert read(file, contacts=1) == ["Write to\n{contact}.", *[HIDDEN] * len(other)]
