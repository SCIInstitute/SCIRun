"""Metrics over (tree, CMake targets, layout). Every number here is static unless noted."""
import collections, os, re, subprocess
from .model import prod_dir, file_targets, HDR
from .layout import ANY, cut


def sccs(nodes, adj):
    """Tarjan, iterative. Returns every strongly connected component, singletons included."""
    index, low, stack, on, out, c = {}, {}, [], set(), [], [0]
    for v0 in sorted(nodes):
        if v0 in index:
            continue
        index[v0] = low[v0] = c[0]; c[0] += 1; stack.append(v0); on.add(v0)
        work = [(v0, iter(sorted(adj.get(v0, ()))))]
        while work:
            u, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = c[0]; c[0] += 1; stack.append(w); on.add(w)
                    work.append((w, iter(sorted(adj.get(w, ())))))
                    break
                if w in on:
                    low[u] = min(low[u], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[u])
                if low[u] == index[u]:
                    comp = []
                    while True:
                        w = stack.pop(); on.discard(w); comp.append(w)
                        if w == u:
                            break
                    out.append(sorted(comp))
    return out


def levels(nodes, adj):
    """Lakos levelization: level = 1 + max level of dependencies; an SCC shares one level."""
    comps = sccs(nodes, adj)
    of = {v: i for i, c in enumerate(comps) for v in c}
    lvl = {}
    for i, c in enumerate(comps):  # Tarjan emits SCCs in reverse topological order
        deps = {of[w] for v in c for w in adj.get(v, ()) if of[w] != i}
        lvl[i] = 1 + max((lvl[d] for d in deps), default=-1)
    return {v: lvl[of[v]] for v in nodes}, comps


class Analysis:
    def __init__(self, tree, targets, layout, meas=None):
        self.T, self.C, self.L, self.M = tree, targets, layout, meas
        self.tgt = file_targets(targets)
        self.row = {p: layout.owner(prod_dir(f.dir)) for p, f in tree.files.items()}
        self.edges = [(f.path, ln, t) for f in tree.files.values() for t, ln in f.incs]
        self._comp = None

    # ---------------------------------------------------------- basics
    def tu_closure(self, p):
        """Headers a TU really reads: the compiler's own deps when measured, else the
        static include walk (which also follows includes behind #ifdef)."""
        if self.M and p in self.M.tus and self.M.tus[p]['inc'] is not None:
            return frozenset(h for h in self.M.tus[p]['inc'] if h in self.T.files)
        return self.T.closure(p)

    def prod_tus(self):
        return [f for f in self.T.tus() if not f.test]

    def secs(self):
        return self.M.seconds() if self.M else {}

    def layer(self, p):
        r = self.row.get(p)
        return r.layer if r else ANY

    def unit(self, p, depth):
        r = self.row.get(p)
        return cut(r.name, depth) if r else None

    def unmapped(self):
        return sorted({prod_dir(f.dir) for p, f in self.T.files.items() if not self.row[p]})

    def upward(self):
        """File-level includes into a higher layer: (src, line, dst, is_test)."""
        out = []
        for s, ln, t in self.edges:
            a, b = self.layer(s), self.layer(t)
            if a is not ANY and b is not ANY and b > a:
                out.append((s, ln, t, self.T.files[s].test))
        return out

    # ---------------------------------------------------------- unit graph
    def unit_graph(self, depth):
        """Production include graph between units at a cut depth."""
        nodes, iface, impl = collections.Counter(), collections.Counter(), collections.Counter()
        for p, f in self.T.files.items():
            u = self.unit(p, depth)
            if u:
                nodes[u] += f.lines
        for s, ln, t in self.edges:
            if self.T.files[s].test:
                continue
            a, b = self.unit(s, depth), self.unit(t, depth)
            if a and b and a != b:
                (iface if self.T.files[s].is_hdr else impl)[(a, b)] += 1
        adj = collections.defaultdict(set)
        for a, b in set(iface) | set(impl):
            adj[a].add(b)
        cyc = [c for c in sccs(nodes, adj) if len(c) > 1]
        return nodes, iface, impl, cyc

    # ---------------------------------------------------------- components
    def components(self):
        """Lakos components (foo.h + foo.cc), production only, with levels and SCCs."""
        if self._comp:
            return self._comp
        comp_files = collections.defaultdict(list)
        for p, f in self.T.files.items():
            if not f.test:
                comp_files[f.comp].append(p)
        adj = collections.defaultdict(set)
        for s, ln, t in self.edges:
            fs, ft = self.T.files[s], self.T.files[t]
            if not fs.test and not ft.test and fs.comp != ft.comp:
                adj[fs.comp].add(ft.comp)
        lvl, comps = levels(comp_files, adj)
        radj = collections.defaultdict(set)
        for a, bs in adj.items():
            for b in bs:
                radj[b].add(a)
        self._comp = dict(files=comp_files, adj=adj, radj=radj, level=lvl, sccs=[c for c in comps if len(c) > 1])
        return self._comp

    def comp_layer(self, c):
        return self.layer(self.components()['files'][c][0])

    # ---------------------------------------------------------- work to reach this layout
    def work(self, depth):
        """Estimate what it takes to satisfy the layout. Each upward component edge a->b
        is fixed by moving b down, moving a up, or changing code. Edges are judged one at
        a time, so this is an estimate, not a plan."""
        K = self.components()
        files, adj, radj = K['files'], K['adj'], K['radj']
        L = self.comp_layer
        def need(c):  # lowest layer c could live in: its highest dependency
            return max((L(d) for d in adj[c] if L(d) is not ANY), default=0)
        def must(c):  # highest layer c could live in: its lowest dependent
            return min((L(d) for d in radj[c] if L(d) is not ANY), default=10 ** 6)
        includers = lambda c: {s for s, ln, t in self.edges if self.T.files[t].comp == c and self.T.files[s].comp != c}
        fixes, moved = collections.Counter(), {}
        items = []
        for a in files:
            for b in adj[a]:
                la, lb = L(a), L(b)
                if la is ANY or lb is ANY or lb <= la:
                    continue
                if need(b) <= la:
                    how, mv = 'move down', b
                elif must(a) >= lb:
                    how, mv = 'move up', a
                else:
                    how, mv = 'code change', None
                fixes[how] += 1
                if mv:
                    moved[mv] = len(includers(mv))
                items.append(dict(src=a, dst=b, how=how, src_layer=la, dst_layer=lb))
        cross_scc = []
        for c in K['sccs']:
            us = {self.unit(files[x][0], depth) for x in c}
            if len(us) > 1:
                cross_scc.append(dict(size=len(c), units=sorted(u for u in us if u), comps=c[:12]))
        return dict(upward_comp_edges=sum(fixes.values()), fixes=dict(fixes), files_to_move=len(moved),
                    include_lines_to_rewrite=sum(moved.values()), items=items, cross_unit_sccs=cross_scc,
                    upward_include_lines=sum(1 for u in self.upward() if not u[3]))

    # ---------------------------------------------------------- build
    def build(self, depth, secs=None):
        """Static compile cost (lines each TU parses, internal headers only) and how far
        a header change in one unit reaches into others. secs: TU path -> real seconds."""
        tus = self.prod_tus()
        secs = secs if secs is not None else (self.secs() or None)
        reach = collections.Counter()
        unit_cost, unit_secs, unit_tus = collections.Counter(), collections.Counter(), collections.Counter()
        exposure = collections.defaultdict(set)  # unit -> TUs outside it that include its headers
        total = 0
        for f in tus:
            cl = self.tu_closure(f.path)
            cost = f.lines + sum(self.T.files[h].lines for h in cl)
            total += cost
            u = self.unit(f.path, depth)
            unit_cost[u] += cost; unit_tus[u] += 1
            if secs:
                unit_secs[u] += secs.get(f.path, 0)
            for h in cl:
                reach[h] += 1
                hu = self.unit(h, depth)
                if hu and hu != u:
                    exposure[hu].add(f.path)
        api = collections.defaultdict(set)
        for s, ln, t in self.edges:
            if self.T.files[s].test:
                continue
            a, b = self.unit(s, depth), self.unit(t, depth)
            if a and b and a != b:
                api[b].add(t)
        top = sorted(reach.items(), key=lambda kv: -kv[1])[:15]
        units = sorted(set(unit_tus) | set(api))
        return dict(tus=len(tus), parsed_lines=total, seconds=round(sum(unit_secs.values()), 1) if secs else None,
                    top_headers=[[h, n, self.unit(h, depth)] for h, n in top],
                    units={u: dict(tus=unit_tus[u], parsed_lines=unit_cost[u], seconds=round(unit_secs[u], 1) if secs else None,
                                   exposure=len(exposure[u]), api_headers=len(api[u])) for u in units if u})

    # ---------------------------------------------------------- include vs link
    def links(self, depth, symbols=None):
        """Compare three dependency graphs between CMake targets:
        include (a file of A includes a header owned by B), declared (target_link_libraries),
        and, with symbols, actual (A has an undefined symbol that B defines)."""
        C = self.C
        if symbols is None and self.M:
            symbols = collections.Counter()
            for (x, y), n in self.M.symbols.items():
                a, b = self.tgt.get(x), self.tgt.get(y)
                if a and b and a != b:
                    symbols[(a, b)] += n
        has_src = {t.name: {os.path.splitext(s)[0] for s in t.sources if not s.endswith(HDR)} for t in C.values()}
        inc, needs = collections.Counter(), set()
        for s, ln, t in self.edges:
            a, b = self.tgt.get(s), self.tgt.get(t)
            if a and b and a != b:
                inc[(a, b)] += 1
                if os.path.splitext(t)[0] in has_src[b]:
                    needs.add((a, b))
        declared = {(a.name, b) for a in C.values() for b in a.links}
        closure = {}
        def reach(a):
            if a not in closure:
                seen, st = set(), [a]
                while st:
                    for b in C[st.pop()].links:
                        if b not in seen:
                            seen.add(b); st.append(b)
                closure[a] = seen
            return closure[a]
        built = {self.tgt[p] for p in (self.M.tus if self.M else ()) if p in self.tgt}
        pairs = []
        for a, b in sorted(set(inc) | declared | {k for k, v in (symbols or {}).items() if v}):
            d, i = (a, b) in declared, (a, b) in inc
            sym = symbols.get((a, b), 0 if a in built else None) if symbols is not None else None
            if d and i:
                cat = 'declared + included' if (a, b) in needs else 'declared, header-only use'
            elif i:
                cat = ('undeclared, header-only' if (a, b) not in needs else
                       'undeclared, linked transitively' if b in reach(a) else 'undeclared, unresolved')
            elif d:
                cat = ('declared, never included' if sym is None else
                       'declared, used via other headers' if sym else 'declared, unused')
            else:
                cat = 'undeclared, used via other headers'
            pairs.append(dict(a=a, b=b, cat=cat, includes=inc.get((a, b), 0), symbols=sym, kind=C[a].kind))
        def unit_of_target(t):
            us = collections.Counter(self.unit(s, depth) for s in C[t].sources)
            us.pop(None, None)
            return us.most_common(1)[0][0] if us else None
        tu = {t: unit_of_target(t) for t in C}
        g = {'include': set(), 'link': set()}
        for p in pairs:
            ua, ub = tu[p['a']], tu[p['b']]
            if ua and ub and ua != ub and p['kind'] != 'test':
                if p['includes']:
                    g['include'].add((ua, ub))
                if p['cat'].startswith('declared'):
                    g['link'].add((ua, ub))
        unit_cycles = {}
        for k, es in g.items():
            adj = collections.defaultdict(set)
            for a, b in es:
                adj[a].add(b)
            unit_cycles[k] = [c for c in sccs({x for e in es for x in e}, adj) if len(c) > 1]
        return dict(pairs=pairs, summary=dict(collections.Counter(p['cat'] for p in pairs if p['kind'] != 'test')),
                    unit_edges={k: sorted(map(list, v)) for k, v in g.items()}, unit_cycles=unit_cycles,
                    target_unit=tu, unowned_sources=sorted(p for p, f in self.T.files.items()
                                                           if not f.is_hdr and p not in self.tgt))

    # ---------------------------------------------------------- moving one file or component
    def move(self, what, dest_dir, depth):
        """Price moving a component (or one file, or a directory) to another directory."""
        T = self.T
        if what in T.files:
            moving = [what]
        elif os.path.isdir(os.path.join(T.root, what)):
            moving = [p for p in T.files if p == what or p.startswith(what.rstrip('/') + '/')]
        else:
            moving = [p for p, f in T.files.items() if f.comp == what]
        if not moving:
            raise SystemExit(f'nothing matches {what}')
        mset = set(moving)
        dr = self.L.owner(prod_dir(dest_dir))
        dl = dr.layer if dr else ANY
        rewrites = sorted({(s, ln) for s, ln, t in self.edges if t in mset and s not in mset})
        deps_out = [(s, t) for s, ln, t in self.edges if s in mset and t not in mset]
        up = sorted({t for s, t in deps_out if dl is not ANY and self.layer(t) is not ANY and self.layer(t) > dl})
        down = sorted({s for s, ln in rewrites if dl is not ANY and self.layer(s) is not ANY and self.layer(s) < dl})
        src_targets = sorted({self.tgt[p] for p in moving if p in self.tgt})
        dest_target = next((t.name for t in self.C.values() if t.dir == dest_dir and t.kind == 'lib'), None)
        need_links = sorted({self.tgt[t] for s, t in deps_out if t in self.tgt} - {dest_target}
                            - (self.C[dest_target].links if dest_target else set()))
        tus = sum(1 for f in T.tus() if mset & T.closure(f.path) or f.path in mset)
        old = sorted({self.layer(p) for p in moving}, key=lambda x: -1 if x is None else x)
        return dict(files=moving, from_rows=sorted({self.row[p].name for p in moving if self.row[p]}),
                    to_row=dr.name if dr else None, from_layer=old, to_layer=dl,
                    include_lines_to_rewrite=len(rewrites), files_to_edit=len({s for s, ln in rewrites}),
                    new_upward_deps=up, new_upward_dependents=down, cmake_targets_losing=src_targets,
                    cmake_target_gaining=dest_target, links_to_add=need_links, tus_recompiled=tus,
                    verdict='clean' if not up and not down else 'creates violations')

    # ---------------------------------------------------------- history

    def history(self, repo, depth, limit=None):
        """Replay git history: which commits added an include this layout forbids, or a
        dependency between units that did not exist before (a review signal)."""
        commits = git_commits(repo, self.T.root, tuple(sorted(self.T.skip)), limit)
        out = []
        for c0 in commits:
            c = dict(c0)
            out.append(c)
            c['up'], c['new_edges'] = [], set()
            c['unmapped'] = sorted({f for f in c['touched'] if f.endswith(HDR + ('.c', '.cc', '.cpp', '.cxx'))
                                    and not self.L.owner(prod_dir(os.path.dirname(f)))})
            for f, adds in c['add'].items():
                test = any(p in ('Tests', 'Test') for p in os.path.dirname(f).split('/'))
                rs = self.L.owner(prod_dir(os.path.dirname(f)))
                for t in adds - c['rem'][f]:  # moved or reformatted lines are not new
                    td = prod_dir(os.path.dirname(t))
                    if not os.path.isdir(os.path.join(self.T.root, td.split('/')[0])):
                        continue  # external header
                    rt = self.L.owner(td)
                    if not rs or not rt or test:
                        continue
                    if rs.layer is not ANY and rt.layer is not ANY and rt.layer > rs.layer:
                        c['up'].append(f'{f} -> {t}')
                    ua, ub = cut(rs.name, depth), cut(rt.name, depth)
                    if ua != ub:
                        c['new_edges'].add((ua, ub))
        rows = [dict(id=c['id'], date=c['date'], msg=c['msg'], files=len(c['touched']), upward=c['up'][:5],
                     n_upward=len(c['up']), cross=[list(e) for e in sorted(c['new_edges'])], unmapped=c['unmapped'][:5])
                for c in out]
        return dict(commits=len(rows), failing=sum(1 for r in rows if r['n_upward']),
                    crossing=sum(1 for r in rows if r['cross']), map_edits=sum(1 for r in rows if r['unmapped']),
                    first=rows[0]['date'] if rows else None, last=rows[-1]['date'] if rows else None, rows=rows,
                    note='cross: unit pairs a commit added an #include across (not necessarily a new dependency)')


_GIT = {}


def git_commits(repo, src_root, skip=(), limit=None):
    """Parsed `git log -p` over src_root: per commit, files touched and #include lines
    added/removed per file. Shallow-clone grafts are dropped: they add the whole tree."""
    key = (repo, src_root, skip, limit)
    if key in _GIT:
        return _GIT[key]
    root = os.path.relpath(src_root, repo).replace(os.sep, '/')
    cmd = ['git', '-C', repo, 'log', '--no-merges', '--reverse', '-U0', '-p', '--format=@@@%h %ad %s',
           '--date=short', '--', root]
    if limit:
        cmd[4:4] = [f'-{limit}']
    out = subprocess.run(cmd, capture_output=True, text=True, errors='ignore').stdout
    inc = re.compile(r'^([+-])\s*#\s*include\s*[<"]([^>"]+)[>"]')
    commits, cur, f = [], None, None
    for line in out.splitlines():
        if line.startswith('@@@'):
            hid, date, *msg = line[3:].split(' ', 2)
            cur = dict(id=hid, date=date, msg=(msg or [''])[0][:80], add=collections.defaultdict(set),
                       rem=collections.defaultdict(set), touched=set())
            commits.append(cur)
        elif line.startswith('+++ ') or line.startswith('--- a/'):
            path = line[6:] if line[4:6] in ('b/', 'a/') else None
            if path and path.startswith(root + '/') and path[len(root) + 1:].split('/')[0] not in skip:
                path = path[len(root) + 1:]
                cur['touched'].add(path)
                f = path if line.startswith('+++') else f
            elif line.startswith('+++ '):
                f = None
        elif f and cur is not None:
            m = inc.match(line)
            if m:
                cur['add' if m.group(1) == '+' else 'rem'][f].add(m.group(2))
    r = subprocess.run(['git', '-C', repo, 'rev-parse', '--git-path', 'shallow'], capture_output=True, text=True)
    sp = os.path.join(repo, r.stdout.strip())
    grafts = set(open(sp).read().split()) if os.path.exists(sp) else set()
    commits = [c for c in commits if not any(g.startswith(c['id']) for g in grafts)]
    _GIT[key] = commits
    return commits


def ninja_seconds(build_dir, src_root):
    """Real compile seconds per source file, from .ninja_log and compile_commands.json."""
    import json
    log = os.path.join(build_dir, '.ninja_log')
    db = os.path.join(build_dir, 'compile_commands.json')
    if not (os.path.exists(log) and os.path.exists(db)):
        return {}
    obj2src = {}
    for e in json.load(open(db)):
        o = e.get('output') or (re.search(r'-o\s+(\S+)', e.get('command', '')) or [None, None])[1]
        if o:
            src = os.path.relpath(os.path.join(e['directory'], e['file']), src_root).replace(os.sep, '/')
            obj2src[os.path.normpath(o)] = src
    secs = {}
    for line in open(log):
        if line.startswith('#'):
            continue
        p = line.rstrip('\n').split('\t')
        if len(p) >= 4 and os.path.normpath(p[3]) in obj2src:
            secs[obj2src[os.path.normpath(p[3])]] = (int(p[1]) - int(p[0])) / 1000
    return secs


def symbol_links(build_dir, targets):
    """(A, B) -> count of symbols A uses that B defines, from nm on built libraries."""
    libs = {}
    for d, ds, fs in os.walk(build_dir):
        for f in fs:
            m = re.match(r'lib(.+?)\.(a|so|dylib)$', f)
            if m and m.group(1) in targets:
                libs[m.group(1)] = os.path.join(d, f)
    defined, undef = {}, collections.defaultdict(set)
    for t, path in libs.items():
        out = subprocess.run(['nm', '-P', '--no-sort', path], capture_output=True, text=True, errors='ignore').stdout
        for line in out.splitlines():
            p = line.split()
            if len(p) < 2 or p[0].endswith(':'):
                continue
            sym, typ = p[0], p[1]
            if typ == 'U':
                undef[t].add(sym)
            elif typ in 'TDBRVWtdbr' and typ.isupper():
                defined.setdefault(sym, t)
    out = collections.Counter()
    for a, syms in undef.items():
        for s in syms:
            b = defined.get(s)
            if b and b != a:
                out[(a, b)] += 1
    return dict(out), sorted(libs)


def derive_bottom_up(tree, bands=4, dir_depth=None):
    """Bottom-up layout: levelize directories by their include graph and band the levels.
    A directory cycle becomes one name, so bands (depth 1) and directories (depth 3) never
    cycle; depth 2 groups by top folder inside a band and can."""
    key = lambda d: '/'.join(d.split('/')[:dir_depth]) if dir_depth else d
    dirs, adj, touched = collections.Counter(), collections.defaultdict(set), set()
    for f in tree.files.values():
        if not f.test:
            dirs[key(f.dir)] += f.lines
    for f in tree.files.values():
        if f.test:
            continue
        for t, ln in f.incs:
            a, b = key(f.dir), key(tree.files[t].dir)
            if a != b:
                adj[a].add(b)
                touched.update((a, b))
    lvl, comps = levels(dirs, adj)
    top = max(lvl.values())
    order = sorted(dirs, key=lambda d: lvl[d])
    total, acc, cuts = sum(dirs.values()), 0, {}
    for d in order:  # bands of roughly equal code size, bottom first
        cuts.setdefault(lvl[d], min(bands - 1, int(bands * acc / total)))
        acc += dirs[d]
    names = ['base', 'mid', 'upper', 'top', 'apex', 'crown'][:bands] if bands <= 6 else [f'b{i}' for i in range(bands)]
    knots = [c for c in comps if len(c) > 1]
    knot = {}
    for i, c in enumerate(sorted(knots, key=lambda c: -sum(dirs[d] for d in c))):
        big = max(c, key=lambda d: dirs[d])
        for d in c:
            knot[d] = (big.split('/')[0].lower(), f'knot{i + 1}')
    rows = []
    for d in sorted(dirs, key=lambda d: (lvl[d], d)):
        if not d:
            continue
        if d in knot:
            top_dir, leaf = knot[d]
        else:
            top_dir, leaf = d.split('/')[0].lower(), re.sub(r'[^a-z0-9]+', '_', d.lower())
        band = names[cuts[lvl[d]]] if d in touched else 'orphan'
        rows.append((d, f'{band}.{top_dir}.{leaf}', lvl[d]))
    # directories holding only tests still need a row so their tests are mapped
    test_only = sorted({key(prod_dir(f.dir)) for f in tree.files.values() if f.test} - set(dirs) - {''})
    for d in test_only:
        rows.append((d, f"tests.{d.split('/')[0].lower()}.{re.sub(r'[^a-z0-9]+', '_', d.lower())}", '*'))
    return rows, top, len(knots)
