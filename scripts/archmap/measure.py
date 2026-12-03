"""Capture what a real build knows: exact header deps per TU (ninja -t deps), compile
seconds (.ninja_log), compile flags (compile_commands.json) and symbol links (nm on objects).

The result is a gzip JSON file that travels with the repo, so analysis runs without a build.
"""
import collections, gzip, json, os, platform, re, subprocess, time

EXT_GROUPS = [('boost', r'/boost/'), ('eigen', r'/[Ee]igen'), ('qt', r'/Qt|/qt'), ('python', r'/python3'),
              ('teem', r'/teem/'), ('spdlog', r'/spdlog/'), ('glm', r'/glm/'), ('libstdc++', r'/c\+\+/'),
              ('system', r'^/usr/')]


def ext_group(path):
    for name, pat in EXT_GROUPS:
        if re.search(pat, path):
            return name
    return 'other'


def _rel(path, root):
    r = os.path.relpath(path, root).replace(os.sep, '/')
    return None if r.startswith('..') else r


def capture(build_dir, src_root, out, note=''):
    build_dir, src_root = os.path.abspath(build_dir), os.path.abspath(src_root)
    db = json.load(open(os.path.join(build_dir, 'compile_commands.json')))
    obj2src, flags = {}, collections.Counter()
    for e in db:
        cmd = e.get('command') or ' '.join(e.get('arguments', []))
        o = e.get('output') or (re.search(r'\s-o\s+(\S+)', cmd) or [None, None])[1]
        src = _rel(os.path.join(e['directory'], e['file']), src_root)
        if o and src:
            obj2src[os.path.normpath(os.path.join(e['directory'], o))] = src
        for f in re.findall(r'\s(-O\d|-g\S*|-std=\S+)', cmd):
            flags[f] += 1
    # seconds: last entry per output wins (ninja appends on rebuild)
    secs = {}
    for line in open(os.path.join(build_dir, '.ninja_log')):
        p = line.rstrip('\n').split('\t')
        if line.startswith('#') or len(p) < 4:
            continue
        o = os.path.normpath(os.path.join(build_dir, p[3]))
        if o in obj2src:
            secs[obj2src[o]] = (int(p[1]) - int(p[0])) / 1000
    # exact header deps as the compiler saw them, conditional includes resolved
    deps_out = subprocess.run(['ninja', '-C', build_dir, '-t', 'deps'], capture_output=True, text=True).stdout
    headers, hid = [], {}
    tus = {}
    cur = None
    for line in deps_out.splitlines():
        if line and not line.startswith(' '):
            o = os.path.normpath(os.path.join(build_dir, line.split(':')[0]))
            cur = obj2src.get(o)
            if cur:
                tus[cur] = dict(s=secs.get(cur), inc=[], gen=0, ext=collections.Counter(), obj=o)
        elif cur and line.strip():
            p = os.path.normpath(os.path.join(build_dir, line.strip()))
            r = _rel(p, src_root)
            if r == cur:
                continue
            if r:
                if r not in hid:
                    hid[r] = len(headers); headers.append(r)
                tus[cur]['inc'].append(hid[r])
            elif _rel(p, build_dir):
                tus[cur]['gen'] += 1
            else:
                tus[cur]['ext'][ext_group(p)] += 1
    # file-level link graph: which object defines what another object needs
    defined, undef = {}, {}
    for src, t in tus.items():
        if not os.path.exists(t['obj']):
            continue
        res = subprocess.run(['nm', '-P', t['obj']], capture_output=True, text=True, errors='ignore').stdout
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
    cc = subprocess.run(['c++', '--version'], capture_output=True, text=True).stdout.splitlines()[:1]
    data = dict(captured=time.strftime('%Y-%m-%d'), note=note, host=f'{platform.system()} {platform.machine()}, {os.cpu_count()} cores',
                compiler=cc[0] if cc else '', flags=flags.most_common(6), headers=headers,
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
        self.meta = {k: d[k] for k in ('captured', 'note', 'host', 'compiler', 'flags')}
        H = d['headers']
        self.tus = {k: dict(s=v['s'], inc=frozenset(H[i] for i in v['inc']), gen=v['gen'], ext=v['ext'])
                    for k, v in d['tus'].items()}
        self.symbols = collections.Counter({(a, b): n for a, b, n in d['symbols']})

    def seconds(self):
        return {k: v['s'] for k, v in self.tus.items() if v['s'] is not None}
