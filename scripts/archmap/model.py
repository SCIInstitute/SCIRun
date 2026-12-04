"""Physical model of a C++ tree: files, resolved #includes, CMake targets and links."""
import collections, os, re

HDR = ('.h', '.hh', '.hpp', '.hxx', '.inl', '.tcc')
SRC = ('.c', '.cc', '.cpp', '.cxx')
TEST_DIRS = {'Tests', 'Test', 'tests', 'test', 'UnitTests'}
INC = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]')


class File:
    __slots__ = ('path', 'dir', 'lines', 'is_hdr', 'incs', 'ext', 'test', 'comp')

    def __init__(self, path, lines, incs, ext):
        self.path, self.lines, self.incs, self.ext = path, lines, incs, ext
        self.dir = os.path.dirname(path)
        self.is_hdr = path.endswith(HDR)
        self.test = any(p in TEST_DIRS for p in self.dir.split('/'))
        # Lakos component: foo.h + foo.cc in one directory
        self.comp = os.path.splitext(path)[0]


def prod_dir(d):
    """Core/Datatypes/Tests -> Core/Datatypes: tests belong to their parent."""
    return '/'.join(p for p in d.split('/') if p not in TEST_DIRS)


class Tree:
    """files: path -> File. incs: list of (target path, line number)."""

    def __init__(self, root, skip=(), include_roots=()):
        """include_roots: extra directories, relative to root, that #include <x> resolves against
        (for trees with a separate include/ folder). The root itself is always one."""
        self.root, self.skip = root, set(skip)
        self.inc_roots = [r.strip('/') for r in include_roots if r not in ('', '.')]
        self.files = {}
        raw = {}
        for d, ds, fs in os.walk(root):
            rel = os.path.relpath(d, root).replace(os.sep, '/')
            rel = '' if rel == '.' else rel
            if rel.split('/')[0] in self.skip:
                ds[:] = []
                continue
            ds.sort()
            for f in sorted(fs):
                if f.endswith(HDR + SRC):
                    raw[f'{rel}/{f}' if rel else f] = None
        for p in raw:
            incs, ext, n = [], collections.Counter(), 0
            with open(os.path.join(root, p), errors='ignore') as fh:
                for n, text in enumerate(fh, 1):
                    m = INC.match(text)
                    if not m:
                        continue
                    tgt = self._resolve(p, m.group(1), m.group(2), raw)
                    if tgt:
                        incs.append((tgt, n))
                    else:
                        ext[m.group(2).split('/')[0]] += 1
            self.files[p] = File(p, n, incs, ext)
        self._closure = {}

    def _resolve(self, src, kind, inc, known):
        here = os.path.normpath(os.path.join(os.path.dirname(src), inc)).replace(os.sep, '/')
        rooted = [inc] + [f'{r}/{inc}' for r in self.inc_roots]
        cands = rooted + [here] if kind == '<' else [here] + rooted
        for c in cands:
            if c in known:
                return c
        return None

    def closure(self, p):
        """Internal headers a file pulls in transitively (memoised, cycle-safe)."""
        if p in self._closure:
            return self._closure[p]
        seen, stack = set(), [p]
        while stack:
            for t, _ in self.files[stack.pop()].incs:
                if t not in seen:
                    seen.add(t)
                    stack.append(t)
        seen.discard(p)
        self._closure[p] = frozenset(seen)
        return self._closure[p]

    def tus(self):
        return [f for f in self.files.values() if not f.is_hdr]


# ---------------------------------------------------------------- CMake

CMD = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*\(')
LIB_CMDS = {'add_library': 'lib', 'add_executable': 'exe'}
KEYWORDS = {'PUBLIC', 'PRIVATE', 'INTERFACE', 'STATIC', 'SHARED', 'MODULE', 'OBJECT',
            'WIN32', 'MACOSX_BUNDLE', 'EXCLUDE_FROM_ALL', 'debug', 'optimized', 'general'}


def _cmake_commands(text):
    """Yield (name, [args]) with comments stripped and parens balanced."""
    text = re.sub(r'#\[\[.*?\]\]', '', text, flags=re.S)
    text = re.sub(r'(?m)#.*$', '', text)
    i = 0
    while True:
        m = CMD.search(text, i)
        if not m:
            return
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += {'(': 1, ')': -1}.get(text[j], 0)
            j += 1
        body = text[m.end():j - 1]
        args = re.findall(r'"[^"]*"|[^\s()]+', body)
        yield m.group(1).lower(), [a.strip('"') for a in args]
        i = j


class Target:
    __slots__ = ('name', 'kind', 'dir', 'sources', 'links')

    def __init__(self, name, kind, d):
        self.name, self.kind, self.dir, self.sources, self.links = name, kind, d, set(), set()


def parse_cmake(root, skip=(), commands=None, variables=None):
    """Static read of CMakeLists.txt: targets, their sources and target_link_libraries.

    commands: extra target-defining macros, {'my_add_library': 'lib'|'exe'|'test'}.
    A macro is assumed to take the target name first and sources after it.
    variables: values for variables set outside the tree (e.g. by a superbuild).
    Conditions are ignored (union of all branches); unknown variables expand to nothing.
    """
    cmds = dict(LIB_CMDS, **{k.lower(): v for k, v in (commands or {}).items()})
    base = {'CMAKE_SOURCE_DIR': root, 'PROJECT_SOURCE_DIR': root, 'CMAKE_CURRENT_LIST_DIR': root}
    base.update(variables or {})
    targets, links, scope = {}, collections.defaultdict(set), {}
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, '/')
        rel = '' if rel == '.' else rel
        if rel.split('/')[0] in skip:
            ds[:] = []
            continue
        # a subdirectory starts with its parent's variables, as add_subdirectory does
        var = dict(scope.get(os.path.dirname(d), base))
        var['CMAKE_CURRENT_SOURCE_DIR'] = d
        scope[d] = var
        if 'CMakeLists.txt' not in fs:
            continue
        exp = lambda a: [x for x in re.sub(r'\$\{([^}]+)\}', lambda m: var.get(m.group(1), ''), a).split(';') if x]
        for name, args in _cmake_commands(open(os.path.join(d, 'CMakeLists.txt'), errors='ignore').read()):
            if name == 'set' and args:
                var[args[0]] = ';'.join(x for a in args[1:] if a not in ('CACHE', 'PARENT_SCOPE') for x in exp(a))
            elif name == 'list' and len(args) > 2 and args[0].upper() == 'APPEND':
                var[args[1]] = ';'.join(filter(None, [var.get(args[1], '')] + [x for a in args[2:] for x in exp(a)]))
            elif name == 'project' and args:
                var.setdefault(f'{args[0]}_SOURCE_DIR', d)
            elif name in cmds and args and exp(args[0]):
                tn = exp(args[0])[0]
                t = targets.setdefault(tn, Target(tn, cmds[name], rel))
                for a in args[1:]:
                    for x in exp(a):
                        if x in KEYWORDS:
                            continue
                        full = os.path.normpath(x if os.path.isabs(x) else os.path.join(d, x))
                        r = os.path.relpath(full, root).replace(os.sep, '/')
                        if r.endswith(HDR + SRC) and not r.startswith('..'):
                            t.sources.add(r)
            elif name == 'target_sources' and args and exp(args[0]) and exp(args[0])[0] in targets:
                t = targets[exp(args[0])[0]]
                for a in args[1:]:
                    for x in exp(a):
                        full = os.path.normpath(x if os.path.isabs(x) else os.path.join(d, x))
                        r = os.path.relpath(full, root).replace(os.sep, '/')
                        if r.endswith(HDR + SRC) and not r.startswith('..'):
                            t.sources.add(r)
            elif name == 'target_link_libraries' and args and exp(args[0]):
                for a in args[1:]:
                    links[exp(args[0])[0]].update(x for x in exp(a) if x not in KEYWORDS)
    for n, ls in links.items():
        if n in targets:
            targets[n].links = {l for l in ls if l in targets and l != n}
    return targets


def file_targets(targets):
    own = {}
    for t in targets.values():
        for s in t.sources:
            own.setdefault(s, t.name)
    return own
