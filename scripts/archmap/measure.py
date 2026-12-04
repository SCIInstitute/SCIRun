"""Capture what a real build knows: exact header deps per TU (ninja -t deps), compile
seconds (.ninja_log), compile flags (compile_commands.json) and symbol links (nm on objects).

The result is a gzip JSON file that travels with the repo, so analysis runs without a build.
"""
import collections, gzip, json, os, platform, re, shutil, subprocess, time

EXT_GROUPS = [('boost', r'/boost/'), ('eigen', r'/[Ee]igen'), ('qt', r'/Qt|/qt'), ('python', r'/python3'),
              ('fmt', r'/fmt/'), ('spdlog', r'/spdlog/'), ('glm', r'/glm/'), ('gtest', r'/g(test|mock)/'),
              ('vtk', r'/vtk'), ('opencv', r'/opencv'), ('tbb', r'/tbb/'), ('abseil', r'/absl/'),
              ('protobuf', r'/google/protobuf/'), ('libstdc++', r'/c\+\+/'),
              ('msvc', r'(?i)/(VC|MSVC)/|Windows Kits'), ('system', r'^/usr/|^/Library/|^/Applications/Xcode')]


def ext_group(path):
    for name, pat in EXT_GROUPS:
        if re.search(pat, path):
            return name
    return 'other'


def _rel(path, root):
    r = os.path.relpath(path, root).replace(os.sep, '/')
    return None if r.startswith('..') else r


def ninja_deps(build_dir, obj2src):
    """{object: [absolute header paths]} from `ninja -t deps`; {} if not a Ninja build."""
    ninja = shutil.which('ninja')
    if not ninja or not os.path.exists(os.path.join(build_dir, 'build.ninja')):
        return {}
    out = subprocess.run([ninja, '-C', build_dir, '-t', 'deps'], capture_output=True, text=True).stdout
    deps, cur = {}, None
    for line in out.splitlines():
        if line and not line.startswith(' '):
            o = os.path.normpath(os.path.join(build_dir, line.split(':')[0]))
            cur = o if o in obj2src else None
            if cur:
                deps[cur] = []
        elif cur and line.strip():
            deps[cur].append(os.path.normpath(os.path.join(build_dir, line.strip())))
    return deps


def depfile_deps(obj2src, obj2dir):
    """{object: [absolute header paths]} from compiler depfiles next to the objects (`x.o.d`),
    which CMake's Makefile generator asks gcc/clang to write. MSVC writes none."""
    deps = {}
    for o in obj2src:
        f = next((c for c in (o + '.d', os.path.splitext(o)[0] + '.d') if os.path.exists(c)), None)
        if not f:
            continue
        text = open(f, errors='ignore').read().replace('\\\r\n', ' ').replace('\\\n', ' ')
        rule = text.split('\n', 1)[0]  # first rule only; -MP adds empty rules per header after it
        _, sep, prereq = rule.partition(': ')
        if not sep:
            continue
        paths = [p.replace('\0', ' ') for p in prereq.replace('\\ ', '\0').split()]
        deps[o] = [os.path.normpath(os.path.join(obj2dir[o], p)) for p in paths]
    return deps


def capture(build_dir, src_root, out, note=''):
    build_dir, src_root = os.path.abspath(build_dir), os.path.abspath(src_root)
    db = json.load(open(os.path.join(build_dir, 'compile_commands.json')))
    obj2src, obj2dir, flags = {}, {}, collections.Counter()
    for e in db:
        cmd = e.get('command') or ' '.join(e.get('arguments', []))
        src = _rel(os.path.join(e['directory'], e['file']), src_root)
        # Makefile builds give `output` relative to the build root but `-o` relative to `directory`
        cands = [os.path.normpath(os.path.join(base, o)) for o in
                 (e.get('output'), (re.search(r'\s-o\s+(\S+)', cmd) or [None, None])[1]) if o
                 for base in (e['directory'], build_dir)]
        o = next((c for c in cands if os.path.exists(c)), cands[0] if cands else None)
        if o and src:
            obj2src[o], obj2dir[o] = src, e['directory']
        for f in re.findall(r'\s(-O\d|-g\S*|-std=\S+)', cmd):
            flags[f] += 1
    # seconds: last entry per output wins (ninja appends on rebuild)
    secs = {}
    log = os.path.join(build_dir, '.ninja_log')
    for line in (open(log) if os.path.exists(log) else []):  # Ninja only; other generators give no seconds
        p = line.rstrip('\n').split('\t')
        if line.startswith('#') or len(p) < 4:
            continue
        o = os.path.normpath(os.path.join(build_dir, p[3]))
        if o in obj2src:
            secs[obj2src[o]] = (int(p[1]) - int(p[0])) / 1000
    # exact header deps as the compiler saw them, conditional includes resolved
    deps = ninja_deps(build_dir, obj2src) or depfile_deps(obj2src, obj2dir)
    headers, hid, tus = [], {}, {}
    for o, src in obj2src.items():
        if deps and o not in deps:  # e.g. a TU whose object was never built
            continue
        t = tus[src] = dict(s=secs.get(src), inc=[], gen=0, ext=collections.Counter(), obj=o)
        for p in deps.get(o, ()):
            r = _rel(p, src_root)
            if r == src:
                continue
            if r:
                if r not in hid:
                    hid[r] = len(headers); headers.append(r)
                t['inc'].append(hid[r])
            elif _rel(p, build_dir):
                t['gen'] += 1
            else:
                t['ext'][ext_group(p)] += 1
    if not tus:  # an empty capture would still be the newest and silently replace a good one
        raise SystemExit(f'no compiled sources under {src_root}; if the build used another checkout, pass --src')
    # file-level link graph: which object defines what another object needs
    defined, undef = {}, {}
    nm = shutil.which('nm') or shutil.which('llvm-nm')
    o_of = {v: k for k, v in obj2src.items()}
    for src, t in tus.items():
        t['obj'] = t['obj'] or o_of.get(src)
        if not nm or not t['obj'] or not os.path.exists(t['obj']):
            continue
        res = subprocess.run([nm, '-P', t['obj']], capture_output=True, text=True, errors='ignore').stdout
        u = set()
        for line in res.splitlines():
            p = line.split()
            if len(p) < 2:
                continue
            if p[1] == 'U':
                u.add(p[0])
            elif p[1] in 'TDBRVW':  # strong or weak global definitions
                defined.setdefault(p[0], src)
        undef[src] = u
    sym = collections.Counter()
    for a, us in undef.items():
        for s in us:
            b = defined.get(s)
            if b and b != a:
                sym[(a, b)] += 1
    first = db[0] if db else {}
    exe = (first.get('arguments') or (first.get('command') or 'c++').split())[0]
    try:
        cc = subprocess.run([exe, '--version'], capture_output=True, text=True).stdout.splitlines()[:1]
    except OSError:
        cc = [os.path.basename(exe)]
    data = dict(captured=time.strftime('%Y-%m-%d'), note=note, host=f'{platform.system()} {platform.machine()}, {os.cpu_count()} cores',
                compiler=cc[0] if cc else '', flags=flags.most_common(6), headers=headers,
                exact_deps=bool(deps), symbols_tool=os.path.basename(nm) if nm else None,
                tus={k: dict(s=v['s'], inc=sorted(set(v['inc'])), gen=v['gen'], ext=dict(v['ext'])) for k, v in tus.items()},
                symbols=[[a, b, n] for (a, b), n in sym.items()])
    with gzip.open(out, 'wt') as f:
        json.dump(data, f, separators=(',', ':'))
    return data


class Measurement:
    """Loaded capture. closure(tu) gives exact internal headers; seconds(tu) real time."""

    def __init__(self, path):
        with gzip.open(path, 'rt') as f:
            d = json.load(f)
        self.meta = {k: d.get(k) for k in ('captured', 'note', 'host', 'compiler', 'flags', 'exact_deps', 'symbols_tool')}
        H = d['headers']
        exact = d.get('exact_deps', True)
        # without exact deps a TU has no header list; analysis then falls back to static includes
        self.tus = {k: dict(s=v['s'], inc=frozenset(H[i] for i in v['inc']) if exact else None, gen=v['gen'], ext=v['ext'])
                    for k, v in d['tus'].items()}
        self.symbols = collections.Counter({(a, b): n for a, b, n in d['symbols']})

    def seconds(self):
        return {k: v['s'] for k, v in self.tus.items() if v['s'] is not None}
