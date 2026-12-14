from pathlib import Path

from mutate_test import every_change

PATTERNS = r"""SEPARATOR = re.compile(r"\s[-\u2014]\s|\|")
VERSION = re.compile(r"\b(?:live|remix|8d)\b")
SWAPPED = re.sub("x|[^y]|[^)z]", "a|b", TEXT)
OTHER = other("a|b")
NAMED = re.compile(PATTERN)
"""
PATTERN_PARTS = r"""planted.py:1: <module>: SEPARATOR = re.compile('\\s[-\\u2014]\\s|\\|') -> pass
planted.py:1: <module>: re.compile('\\s[-\\u2014]\\s|\\|') -> re
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> *()
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '[-\\u2014]\\s|\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\s[\\u2014]\\s|\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\s[-]\\s|\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\s\\s|\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\s[-\\u2014]|\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\|'
planted.py:1: <module>: '\\s[-\\u2014]\\s|\\|' -> '\\s[-\\u2014]\\s'
planted.py:2: <module>: VERSION = re.compile('\\b(?:live|remix|8d)\\b') -> pass
planted.py:2: <module>: re.compile('\\b(?:live|remix|8d)\\b') -> re
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> *()
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> '(?:live|remix|8d)\\b'
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> '\\b(?:remix|8d)\\b'
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> '\\b(?:live|8d)\\b'
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> '\\b(?:live|remix)\\b'
planted.py:2: <module>: '\\b(?:live|remix|8d)\\b' -> '\\b(?:live|remix|8d)'
planted.py:3: <module>: SWAPPED = re.sub('x|[^y]|[^)z]', 'a|b', TEXT) -> pass
planted.py:3: <module>: re.sub('x|[^y]|[^)z]', 'a|b', TEXT) -> re
planted.py:3: <module>: 'x|[^y]|[^)z]' -> *()
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x||[^)z]'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x|[^y]|[^z]'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x|[^y]|[^)]'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x|[^y]|'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> '[^y]|[^)z]'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x|[^)z]'
planted.py:3: <module>: 'x|[^y]|[^)z]' -> 'x|[^y]'
planted.py:3: <module>: 'a|b' -> *()
planted.py:3: <module>: TEXT -> *()
planted.py:4: <module>: OTHER = other('a|b') -> pass
planted.py:4: <module>: 'a|b' -> *()
planted.py:5: <module>: NAMED = re.compile(PATTERN) -> pass
planted.py:5: <module>: re.compile(PATTERN) -> re
planted.py:5: <module>: PATTERN -> *()
"""
ATOMS = r"""PC_PATH = re.compile(r"[\\/](?:home|Users)[\\/]+\w|[A-Z0-9]{6}~\d")
TAG = re.compile(r'<dialog\b[^>]*>|<\w+\s[^>]*role="(?:alert)?dialog"[^>]*>')
EDGE = re.compile(r"^\B\D?\S*?\W{2,5}$")
"""
ATOMS_DROPPED = r"""planted.py:1: <module>: PC_PATH = re.compile('[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d') -> pass
planted.py:1: <module>: re.compile('[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d') -> re
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> *()
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '(?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home)[\\\\/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[/]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\]+\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)\\w|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+|[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[AZ0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z09]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[A-Z0-9]{6}~\\d'
planted.py:1: <module>: '[\\\\/](?:home|Users)[\\\\/]+\\w|[A-Z0-9]{6}~\\d' -> '[\\\\/](?:home|Users)[\\\\/]+\\w'
planted.py:2: <module>: TAG = re.compile('<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>') -> pass
planted.py:2: <module>: re.compile('<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>') -> re
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> *()
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b[^>]*>|<\\s[^>]*role="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b[^>]*>|<\\w+[^>]*role="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b[^>]*>|<\\w+\\srole="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog">'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>'
planted.py:2: <module>: '<dialog\\b[^>]*>|<\\w+\\s[^>]*role="(?:alert)?dialog"[^>]*>' -> '<dialog\\b[^>]*>'
planted.py:3: <module>: EDGE = re.compile('^\\B\\D?\\S*?\\W{2,5}$') -> pass
planted.py:3: <module>: re.compile('^\\B\\D?\\S*?\\W{2,5}$') -> re
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> *()
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '\\B\\D?\\S*?\\W{2,5}$'
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '^\\D?\\S*?\\W{2,5}$'
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '^\\B\\S*?\\W{2,5}$'
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '^\\B\\D?\\W{2,5}$'
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '^\\B\\D?\\S*?$'
planted.py:3: <module>: '^\\B\\D?\\S*?\\W{2,5}$' -> '^\\B\\D?\\S*?\\W{2,5}'
"""
FSTRINGS = r"""FOR = re.compile(rf"(?:\s+(?:of|at)\s+{TREE})?\s+for\s+`([^`]+)`")
ITEM = re.compile(rf"^- `({NAME})`:|(?:{OTHER}|\d+?)$", re.MULTILINE)
SPACED = re.sub(rf"\b{WORD}\b", rf"<{WORD}>$", TEXT)
"""
FSTRING_PARTS = r"""planted.py:1: <module>: FOR = re.compile(f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`') -> pass
planted.py:1: <module>: re.compile(f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`') -> re
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> *()
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:at)\\s+{TREE})?\\s+for\\s+`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:of)\\s+{TREE})?\\s+for\\s+`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:of|at){TREE})?\\s+for\\s+`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:of|at)\\s+{TREE})?for\\s+`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for`([^`]+)`'
planted.py:1: <module>: f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`([^`]+)`' -> f'(?:\\s+(?:of|at)\\s+{TREE})?\\s+for\\s+`()`'
planted.py:2: <module>: ITEM = re.compile(f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$', re.MULTILINE) -> pass
planted.py:2: <module>: re.compile(f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$', re.MULTILINE) -> re
planted.py:2: <module>: f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$' -> *()
planted.py:2: <module>: f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$' -> f'- `({NAME})`:|(?:{OTHER}|\\d+?)$'
planted.py:2: <module>: f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$' -> f'^- `({NAME})`:|(?:{OTHER}|)$'
planted.py:2: <module>: f'^- `({NAME})`:|(?:{OTHER}|\\d+?)$' -> f'^- `({NAME})`:|(?:{OTHER}|\\d+?)'
planted.py:2: <module>: re.MULTILINE -> *()
planted.py:3: <module>: SPACED = re.sub(f'\\b{WORD}\\b', f'<{WORD}>$', TEXT) -> pass
planted.py:3: <module>: re.sub(f'\\b{WORD}\\b', f'<{WORD}>$', TEXT) -> re
planted.py:3: <module>: f'\\b{WORD}\\b' -> *()
planted.py:3: <module>: f'\\b{WORD}\\b' -> f'{WORD}\\b'
planted.py:3: <module>: f'\\b{WORD}\\b' -> f'\\b{WORD}'
planted.py:3: <module>: f'<{WORD}>$' -> *()
planted.py:3: <module>: TEXT -> *()
"""
TUPLES = """ROWS = (("a", "A"), ("b", "B"))
REALS = [name for name in (NEW, "")]
first, second = ROWS
PICKED = [first, second]
TYPED = dict[str, int]
"""
TUPLE_ITEMS = """planted.py:1: <module>: ROWS = (('a', 'A'), ('b', 'B')) -> pass
planted.py:1: <module>: (('a', 'A'), ('b', 'B')) -> (('b', 'B'),)
planted.py:1: <module>: (('a', 'A'), ('b', 'B')) -> (('a', 'A'),)
planted.py:1: <module>: ('a', 'A') -> ('A',)
planted.py:1: <module>: ('a', 'A') -> ('a',)
planted.py:1: <module>: ('b', 'B') -> ('B',)
planted.py:1: <module>: ('b', 'B') -> ('b',)
planted.py:2: <module>: REALS = [name for name in (NEW, '')] -> pass
planted.py:2: <module>: (NEW, '') -> ('',)
planted.py:2: <module>: (NEW, '') -> (NEW,)
planted.py:3: <module>: first, second = ROWS -> pass
planted.py:4: <module>: PICKED = [first, second] -> pass
planted.py:5: <module>: TYPED = dict[str, int] -> pass
"""
CASES = """match deck:
    case Deck(1, starting=True, anchor=Anchor(seconds=start)) if start > 60:
        pass
    case {'kind': str(kind), 'size': size, **rest}:
        pass"""
CASE_PARTS = f"""planted.py:1: <module>: {CASES} -> pass
planted.py:2: <module>: Deck(1, starting=True, anchor=Anchor(seconds=start)) -> Deck(1, anchor=Anchor(seconds=start))
planted.py:2: <module>: Deck(1, starting=True, anchor=Anchor(seconds=start)) -> Deck(1, starting=True)
planted.py:2: <module>: 1 -> 2
planted.py:2: <module>: Anchor(seconds=start) -> Anchor()
planted.py:2: <module>: start > 60 -> True
planted.py:2: <module>: start > 60 -> start >= 60
planted.py:2: <module>: 60 -> 61
planted.py:4: <module>: {{'kind': str(kind), 'size': size, **rest}} -> {{'size': size, **rest}}
planted.py:4: <module>: {{'kind': str(kind), 'size': size, **rest}} -> {{'kind': str(kind), **rest}}
"""


def test_each_alternative_and_class_member_of_a_pattern_given_to_re_is_dropped(
    tmp_path: Path,
) -> None:
    assert every_change(tmp_path, PATTERNS) == PATTERN_PARTS


def test_each_atom_and_class_of_a_pattern_is_dropped_with_its_quantifier(
    tmp_path: Path,
) -> None:
    assert every_change(tmp_path, ATOMS) == ATOMS_DROPPED


def test_an_f_string_pattern_is_cut_in_each_text_part_inside_its_own_groups(
    tmp_path: Path,
) -> None:
    assert every_change(tmp_path, FSTRINGS) == FSTRING_PARTS


def test_each_item_of_a_tuple_that_is_read_is_dropped_whatever_it_holds(
    tmp_path: Path,
) -> None:
    assert every_change(tmp_path, TUPLES) == TUPLE_ITEMS


def test_each_named_part_of_a_case_pattern_and_its_guard_is_dropped(
    tmp_path: Path,
) -> None:
    assert every_change(tmp_path, CASES) == CASE_PARTS
