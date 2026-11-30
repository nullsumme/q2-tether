"""src/ui/library/library_scope.c: the card's database.ignore and .database.unignore markers, kept as rules a scan
saves, and the SQL and path checks that leave the ignored folders out of the Library."""
import ctypes as C

import pytest

from conftest import Dirent
from fuzz import hostile
from test_qr_page import World

SCOPE_MAX = 131072
RULES = b'/mnt/data/q2-library-scope'
TOKEN = b'/*q2-library-scope*/1'


class Rule(C.Structure):
    pass


Rule._fields_ = [('next', C.POINTER(Rule)), ('length', C.c_uint), ('visible', C.c_int)]


class Scope(C.Structure):
    _fields_ = [('rules', C.POINTER(Rule)), ('sql', C.c_void_p), ('bytes', C.c_uint), ('ready', C.c_int), ('failed', C.c_int)]


def scope(fw):
    return fw.var('library_scope__scope', Scope)


def add(fw, path, visible=0):
    fw.fn('library_scope__scope_add', None, C.c_char_p, C.c_int)(path, visible)


def rules(fw):
    out, r = [], scope(fw).rules
    while r:
        out.append((C.string_at(C.addressof(r.contents) + C.sizeof(Rule)), r.contents.length, r.contents.visible))
        r = r.contents.next
    return out


def test_a_rule_is_its_folder_with_a_slash(fw):
    scope(fw).bytes = 32
    add(fw, b'/mnt/mmc/A', 1)
    assert rules(fw) == [(b'/mnt/mmc/A/', 11, 1)] and scope(fw).bytes == 32 + 10 * 2 + 96


def test_descendants_come_before_ancestors(fw):
    scope(fw).bytes = 32
    for path in (b'/a', b'/a/b/c', b'/a/b', b'/z'):
        add(fw, path)
    assert [r[0] for r in rules(fw)] == [b'/a/b/c/', b'/a/b/', b'/z/', b'/a/']


def test_the_budget_is_held_to_the_byte(fw):
    s = scope(fw)
    s.bytes = SCOPE_MAX - (5 * 2 + 96)
    add(fw, b'/abcd')
    assert s.failed == 0 and s.bytes == SCOPE_MAX and len(rules(fw)) == 1
    add(fw, b'')
    assert s.failed == 1 and len(rules(fw)) == 1


def query(fw, sql):
    p = fw.fn('library_scope_query', C.c_void_p, C.c_char_p)(sql)
    return C.string_at(p) if p else None


def predicate(fw):
    return query(fw, TOKEN)


def hidden(fw, path):
    return fw.fn('library_scope_hidden', C.c_int, C.c_char_p)(path)


def test_a_rule_as_sql(fw):
    World(fw, {RULES: b'0/mnt/mmc/A\n'})
    assert predicate(fw) == b"case when substr(fileurl,1,11)='/mnt/mmc/A/' collate nocase then 0 else 1 end"


def test_the_closest_marker_is_asked_first(fw):
    World(fw, {RULES: b'0/mnt/mmc/A\n1/mnt/mmc/A/B\n'})
    assert predicate(fw) == (b"case when substr(fileurl,1,13)='/mnt/mmc/A/B/' collate nocase then 1 "
                             b"when substr(fileurl,1,11)='/mnt/mmc/A/' collate nocase then 0 else 1 end")


def test_a_quote_in_a_folders_name_is_doubled(fw):
    World(fw, {RULES: b"0/mnt/mmc/It's\n"})
    assert predicate(fw) == b"case when substr(fileurl,1,14)='/mnt/mmc/It''s/' collate nocase then 0 else 1 end"


def test_substr_counts_characters_not_bytes(fw):
    World(fw, {RULES: '0/mnt/mmc/é好\n'.encode()})
    assert b'substr(fileurl,1,12)' in predicate(fw)


def test_no_rules_show_everything(fw):
    World(fw)
    assert predicate(fw) == b'1'
    assert query(fw, b'select 1') == b'select 1'


def test_a_query_is_expanded_where_its_token_is(fw):
    World(fw)
    assert query(fw, b'select * from t where ' + TOKEN + b' and x') == b'select * from t where 1 and x'


def test_every_token_in_a_query_is_expanded(fw):
    World(fw, {RULES: b'0/mnt/mmc/A\n'})
    rule = predicate(fw)
    assert query(fw, TOKEN + b' and (' + TOKEN + b')') == rule + b' and (' + rule + b')'


def test_no_query_no_copy(fw):
    assert fw.fn('library_scope_query', C.c_void_p, C.c_char_p)(None) is None


@pytest.mark.parametrize('raw', [b'x/mnt\n', b'2/mnt\n', b'0mnt\n', b'0\n', b'\n', b'0/mnt/mmc/A', b'0/a\n1'])
def test_a_bad_rules_file_ignores_the_markers(fw, raw):
    World(fw, {RULES: raw})
    assert predicate(fw) == b'1' and hidden(fw, b'/mnt/mmc/A/x') == 0


def test_rules_too_big_for_their_budget_ignore_the_markers(fw):
    line = b'0/mnt/mmc/' + b'a' * 200 + b'\n'  # 514 bytes of budget each, after the first 32
    world = World(fw, {RULES: line * 254})
    assert predicate(fw).count(b'when') == 254
    world.files[RULES] = line * 255
    scope(fw).ready = 0
    assert predicate(fw) == b'1'


def test_the_worst_rules_fit_their_sql(fw):
    line = b"0/mnt/mmc/" + b"'" * 1000 + b'\n'
    World(fw, {RULES: line * 40})
    sql = predicate(fw)
    assert sql.startswith(b'case when') and sql.endswith(b'else 1 end') and sql.count(b'when') == 40


def test_a_file_as_big_as_its_buffer_is_refused(fw):
    World(fw, {RULES: (b'0/a\n' * SCOPE_MAX)[:SCOPE_MAX]})
    assert predicate(fw) == b'1'


@pytest.mark.parametrize('path,yes', [
    (b'/mnt/mmc/A/x.flac', 1), (b'/MNT/MMC/a/x.flac', 1), (b'/mnt/mmc/A/B/x.flac', 0), (b'/mnt/mmc/A/B/C/x', 0), (b'/mnt/mmc/Ab/x', 0),
    (b'/mnt/mmc/A', 0), (b'/mnt/mmc/x.flac', 0), (b'/other/A/x', 0), (b'', 0),
])
def test_a_path_under_the_closest_marker(fw, path, yes):
    World(fw, {RULES: b'0/mnt/mmc/A\n1/mnt/mmc/A/B\n'})
    assert hidden(fw, path) == yes


def test_no_path_is_not_hidden(fw):
    assert hidden(fw, None) == 0


def test_rules_are_read_once_until_a_scan(fw):
    world = World(fw, {RULES: b'0/mnt/mmc/A\n'})
    assert hidden(fw, b'/mnt/mmc/A/x') == 1
    world.files[RULES] = b''
    assert hidden(fw, b'/mnt/mmc/A/x') == 1
    fw.fn('library_scope_scan', None)()
    assert hidden(fw, b'/mnt/mmc/A/x') == 0


def walked(fw, dirs, files=()):
    world = World(fw, {f: b'' for f in files}, dirs)
    fw.fn('library_scope_scan', None)()
    return world


def d(name, kind=4):
    return Dirent(d_name=name, d_type=kind)


def test_a_scan_saves_each_marker_folder(fw):
    world = walked(fw, {b'/mnt/mmc': [d(b'A'), d(b'B'), d(b'.hidden'), d(b'file', 8)], b'/mnt/mmc/A': [], b'/mnt/mmc/B': [d(b'C')], b'/mnt/mmc/B/C': []},
                   [b'/mnt/mmc/A/database.ignore', b'/mnt/mmc/B/C/.database.unignore'])
    assert world.written[RULES + b'.tmp'] == b'0/mnt/mmc/A\n1/mnt/mmc/B/C\n'
    assert world.of('rename') == [(RULES + b'.tmp', RULES)]


def test_unignore_wins_in_one_folder(fw):
    world = walked(fw, {b'/mnt/mmc': []}, [b'/mnt/mmc/database.ignore', b'/mnt/mmc/database.unignore'])
    assert world.written[RULES + b'.tmp'] == b'1/mnt/mmc\n'


def test_a_folder_of_that_name_is_no_marker(fw):
    world = walked(fw, {b'/mnt/mmc': [d(b'database.ignore')], b'/mnt/mmc/database.ignore': []})
    assert world.written[RULES + b'.tmp'] == b''


def test_an_unknown_entry_is_looked_at(fw):
    world = walked(fw, {b'/mnt/mmc': [d(b'A', 0), d(b'f', 0)], b'/mnt/mmc/A': []}, [b'/mnt/mmc/f', b'/mnt/mmc/A/database.ignore'])
    assert world.written[RULES + b'.tmp'] == b'0/mnt/mmc/A\n'


def failed(world):
    return (RULES + b'.tmp',) in world.of('unlink') and (RULES,) in world.of('unlink') and not world.of('rename')


def test_a_card_too_deep_leaves_no_rules(fw):
    path, dirs = b'/mnt/mmc', {}
    for _ in range(70):
        dirs[path] = [d(b'x')]
        path += b'/x'
    assert failed(walked(fw, dirs))


def test_a_path_too_long_leaves_no_rules(fw):
    name = b'n' * 255
    path, dirs = b'/mnt/mmc', {}
    for _ in range(6):
        dirs[path] = [d(name)]
        path += b'/' + name
    assert failed(walked(fw, dirs))


def test_a_rules_file_that_cant_open_leaves_none(fw):
    world = World(fw, dirs={b'/mnt/mmc': []})
    fw.mock('fw_fopen', lambda *_: 0)
    fw.fn('library_scope_scan', None)()
    assert failed(world)


def test_a_failed_write_leaves_no_rules(fw):
    world = World(fw, {b'/mnt/mmc/database.ignore': b''}, {b'/mnt/mmc': []})
    world.fail_write = lambda name: True
    fw.fn('library_scope_scan', None)()
    assert failed(world)


def test_hostile_rules_files(fw):
    world = World(fw)
    samples = [b"0/mnt/mmc/A\n1/mnt/mmc/A/It's\n0/mnt/mmc/\xc3\xa9\n"]
    set_ = scope(fw)
    for raw in hostile(47, samples, 800, b"'\n01/", 120, b'\n'):
        world.files[RULES] = raw
        world.names.clear()
        set_.ready = 0
        sql = predicate(fw)
        assert sql == b'1' or (sql.startswith(b'case ') and sql.endswith(b'else 1 end'))
        hidden(fw, b'/mnt/mmc/A/x')
