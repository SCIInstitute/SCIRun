"""archmap: experiment with physical/logical layouts of a C++ tree.

  python3 scripts/archmap check   [--map M] [--strict]   unmapped dirs, upward includes, cycles
  python3 scripts/archmap compare [M ...]                every layout side by side
  python3 scripts/archmap work    [--map M] [--depth N]  what it takes to reach a layout
  python3 scripts/archmap move    WHAT DEST [--map M]    price moving a file, component or dir
  python3 scripts/archmap links   [--build B]            include vs declared link vs symbol deps
  python3 scripts/archmap build   [--build B]            compile cost and cross-unit rebuild reach
  python3 scripts/archmap history [--map M] [--limit N]  what keeping the rules would have cost
  python3 scripts/archmap derive  [--bands N]            write a bottom-up layout from the code
  python3 scripts/archmap weights [--map M] [--by S]     every edge under every weight scheme
  python3 scripts/archmap blast   FILE|DIR|TARGET        who recompiles, across every layout
  python3 scripts/archmap split   HEADER|TARGET [-k N]   simulate breaking it up, blast radius after
  python3 scripts/archmap measure BUILD_DIR [OUT]        capture a build: deps, seconds, symbols
  python3 scripts/archmap export  OUT.json               everything, for the lab page

Layouts live in docs/architecture/layouts/*.archmap. Build measurements live in
docs/architecture/measurements/*.json.gz (made by `measure`); the newest one is used
automatically, so no build is needed to analyse. --no-measure ignores them.
"""
import argparse, collections, glob, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from archmap.model import Tree, parse_cmake            # noqa: E402
from archmap.layout import Layout, ANY                 # noqa: E402
from archmap import analysis as A                      # noqa: E402
from archmap import experiments as X                   # noqa: E402
from archmap.measure import Measurement, capture       # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, '..', '..'))
LAYOUTS = os.path.join(REPO, 'docs', 'architecture', 'layouts')
DEFAULT = os.path.join(LAYOUTS, 'three-tier.archmap')
MEASURE_DIR = os.path.join(REPO, 'docs', 'architecture', 'measurements')

_cache = {}
USE_MEASURE = True


def measurement():
    if not USE_MEASURE:
        return None
    if 'M' not in _cache:
        fs = sorted(glob.glob(os.path.join(MEASURE_DIR, '*.json.gz')), key=os.path.getmtime)
        _cache['M'] = Measurement(fs[-1]) if fs else None
    return _cache['M']


def load(map_path):
    L = Layout(map_path)
    key = (L.root(), tuple(L.skip()))
    if key not in _cache:
        _cache[key] = (Tree(L.root(), L.skip()), parse_cmake(L.root(), L.skip()))
    T, C = _cache[key]
    return A.Analysis(T, C, L, measurement())


def layouts():
    return [load(m) for m in sorted(glob.glob(os.path.join(LAYOUTS, '*.archmap')))]


def summary(an, depth, secs=None):
    nodes, iface, impl, cyc = an.unit_graph(depth)
    total = sum(nodes.values()) or 1
    in_cyc = {u for c in cyc for u in c}
    w = an.work(depth)
    b = an.build(depth, secs)
    return dict(depth=depth, units=len(nodes), edges=len(set(iface) | set(impl)),
                iface_edges=len(iface), impl_only_edges=len(set(impl) - set(iface)),
                cycles=len(cyc), cycle_pct=round(100 * sum(nodes[u] for u in in_cyc) / total, 1),
                largest_pct=round(100 * max(nodes.values()) / total, 1) if nodes else 0,
                upward_lines=w['upward_include_lines'], upward_comp_edges=w['upward_comp_edges'],
                fixes=w['fixes'], files_to_move=w['files_to_move'], rewrite_lines=w['include_lines_to_rewrite'],
                cross_unit_sccs=len(w['cross_unit_sccs']),
                exposure=sum(u['exposure'] for u in b['units'].values()),
                api_headers=sum(u['api_headers'] for u in b['units'].values()),
                map_rows=len(an.L.rows))


def cmd_check(a):
    an = load(a.map)
    st = 0
    print(f'{an.L.title}: {len(an.T.files)} files, {len(an.edges)} internal includes, {len(an.L.rows)} map rows')
    um = an.unmapped()
    if um:
        st = 1
        print(f'\nUNMAPPED ({len(um)}):', *um, sep='\n  ')
    up = [u for u in an.upward() if not u[3]]
    print(f'\nUPWARD INCLUDES ({len(up)}):')
    for s, ln, t, _ in up:
        st = 1
        print(f'  {s}:{ln} -> {t}   [{an.row[s].name} L{an.layer(s)} -> {an.row[t].name} L{an.layer(t)}]')
    print('\nCYCLES by cut depth:')
    for k in range(1, an.L.depth + 1):
        nodes, iface, impl, cyc = an.unit_graph(k)
        print(f'  depth {k}: {len(nodes)} units, {len(set(iface) | set(impl))} edges, {len(cyc)} cycles')
        for c in cyc:
            st = 1
            print('     ' + ' <-> '.join(c))
    tu = [u for u in an.upward() if u[3]]
    if tu:
        print(f'\nTEST REACH-UP ({len(tu)} includes; informational)')
    return st if a.strict else 0


def cmd_compare(a):
    maps = a.maps or sorted(glob.glob(os.path.join(LAYOUTS, '*.archmap')))
    rows = []
    for m in maps:
        an = load(m)
        for k in range(1, an.L.depth + 1):
            s = summary(an, k)
            rows.append([an.L.title, k, s['units'], s['edges'], s['cycles'], f"{s['cycle_pct']}%", s['upward_lines'],
                         s['fixes'].get('code change', 0), s['files_to_move'], s['exposure'], s['map_rows']])
    head = ['layout', 'depth', 'units', 'edges', 'cycles', 'in cycle', 'up incl', 'code fix', 'moves', 'exposure', 'rows']
    w = [max(len(str(r[i])) for r in rows + [head]) for i in range(len(head))]
    for r in [head] + rows:
        print('  '.join(str(x).rjust(w[i]) if i else str(x).ljust(w[i]) for i, x in enumerate(r)))
    print('\nexposure = translation units outside a unit that recompile when its headers change, summed')


def cmd_work(a):
    an = load(a.map)
    w = an.work(a.depth)
    print(f"{an.L.title} at depth {a.depth}: {w['upward_include_lines']} upward include lines, "
          f"{w['upward_comp_edges']} upward component edges")
    for how, n in sorted(w['fixes'].items()):
        print(f'  {how:12} {n}')
    print(f"  {w['files_to_move']} components to move, about {w['include_lines_to_rewrite']} #include lines to rewrite")
    for it in w['items'][:40]:
        print(f"    {it['how']:12} {it['src']} [L{it['src_layer']}] -> {it['dst']} [L{it['dst_layer']}]")
    if w['cross_unit_sccs']:
        print(f"\n  {len(w['cross_unit_sccs'])} component cycles span units; only code changes break them:")
        for c in w['cross_unit_sccs']:
            print(f"    {c['size']} components across {', '.join(c['units'])}")


def cmd_move(a):
    an = load(a.map)
    r = an.move(a.what, a.dest, a.depth)
    print(json.dumps(r, indent=1, default=str) if a.json else '\n'.join(
        f'{k:28} {v if not isinstance(v, list) or len(v) < 8 else v[:8] + [f"... {len(v)} total"]}' for k, v in r.items()))


def cmd_links(a):
    an = load(a.map)
    sym = None
    if a.build:
        sym, libs = A.symbol_links(a.build, an.C)
        print(f'nm read {len(libs)} built libraries')
    r = an.links(a.depth, sym)
    print('Target pairs (tests excluded):')
    for k, v in sorted(r['summary'].items(), key=lambda kv: -kv[1]):
        print(f'  {v:5}  {k}')
    for k in ('include', 'link'):
        print(f"\n{k} graph between depth-{a.depth} units: {len(r['unit_edges'][k])} edges, cycles: {r['unit_cycles'][k] or 'none'}")
    if a.verbose:
        for p in r['pairs']:
            if p['kind'] != 'test' and not p['cat'].startswith('declared + '):
                print(f"  {p['cat']:32} {p['a']} -> {p['b']}  includes={p['includes']} symbols={p['symbols']}")
    print(f"\n{len(r['unowned_sources'])} source files belong to no CMake target (commented out or dead)")


def cmd_build(a):
    an = load(a.map)
    secs = A.ninja_seconds(a.build, an.T.root) if a.build else an.secs() or None
    b = an.build(a.depth, secs)
    print(f"{b['tus']} production TUs parse {b['parsed_lines']:,} lines of internal code"
          + (f", {b['seconds']:.0f} s measured" if secs else ''))
    print('\nunit                             TUs   parsed lines   exposure   api hdrs' + ('   seconds' if secs else ''))
    for u, d in sorted(b['units'].items(), key=lambda kv: -kv[1]['parsed_lines']):
        print(f"{u:30} {d['tus']:5} {d['parsed_lines']:14,} {d['exposure']:10} {d['api_headers']:10}"
              + (f" {d['seconds']:9.0f}" if secs else ''))
    print('\nheaders recompiling the most TUs:')
    for h, n, u in b['top_headers']:
        print(f'  {n:5}  {h}  [{u}]')


def cmd_history(a):
    an = load(a.map)
    h = an.history(REPO, a.depth, a.limit)
    print(f"{h['commits']} commits ({h['first']} .. {h['last']}) replayed against {an.L.title}:\n"
          f"  {h['failing']} would fail CI (added an upward include)\n"
          f"  {h['crossing']} added an include across depth-{a.depth} units (boundary traffic)\n"
          f"  {h['map_edits']} added sources no map row covers (map edit needed)")
    for r in h['rows']:
        if r['n_upward'] or r['unmapped'] or (a.verbose and r['cross']):
            print(f"  {r['id']} {r['date']} {r['msg'][:60]}")
            for u in r['upward'][:3]:
                print(f'      up       {u}')
            for u in r['unmapped'][:3]:
                print(f'      unmapped {u}')
            for e in (r['cross'][:3] if a.verbose else []):
                print(f'      cross    {e[0]} -> {e[1]}')


def cmd_derive(a):
    L = Layout(a.map)
    T = Tree(L.root(), L.skip())
    if a.as_is:
        print('# As-is layout, generated by `archmap derive --as-is`: every directory is its own name,')
        print('# named by its path. No layers (*), so only cycles are checked.')
        print(f'@root {L.meta.get("root", ["."])[0]}\n@skip {" ".join(L.skip())}')
        print('@description The tree as it is on disk: cut by directory depth, no layering.\n')
        dirs = sorted({'/'.join(f.dir.split('/')[:i]) for f in T.files.values() if not f.test
                       for i in range(1, min(3, len(f.dir.split('/'))) + 1) if f.dir})
        w = max(map(len, dirs)) + 2
        for d in dirs:
            print(f"{d:{w}} {'.'.join(x.lower() for x in d.split('/')):58} *")
        return
    rows, top, knots = A.derive_bottom_up(T, a.bands, a.dir_depth)
    print(f'# Bottom-up layout, generated by `archmap derive --bands {a.bands}`. Do not edit by hand.')
    print(f'# Layers are Lakos levels of directories (0..{top}); {knots} directory cycles became one name each')
    print(f'# ("knotN"). Depth 1 bands the levels into {a.bands} slices of similar code size.')
    print(f'@root {L.meta.get("root", ["."])[0]}\n@skip {" ".join(L.skip())}')
    print('@description Generated from the include graph: layers fall out of the code, names do not follow domains.\n')
    w = max(len(r[0]) for r in rows) + 2
    for d, name, lvl in rows:
        print(f'{d:{w}} {name:58} {lvl}')


def cmd_weights(a):
    an = load(a.map)
    W = X.edge_weights(an, a.depth, REPO)
    keys = list(X.SCHEMES)
    short = ['incl', 'files', 'hdrs', 'iface', 'TUs', 'secs', 'parsed', 'syms', 'link', 'cochg', 'cross']
    print(f'{an.L.title}, depth {a.depth}: {len(W)} edges, sorted by {a.by}\n')
    print(f"{'edge':54}" + ''.join(f'{k:>9}' for k in short))
    for (x, y), w in sorted(W.items(), key=lambda kv: -kv[1][a.by])[:a.top]:
        print(f'{x + " -> " + y:54}' + ''.join(f'{fmt(w[k]):>9}' for k in keys))
    print('\n' + '\n'.join(f'  {s:8} {X.SCHEMES[k]}' for s, k in zip(short, keys)))


def fmt(v):
    return f'{v / 1e6:.1f}M' if v >= 1e6 else f'{v / 1e3:.0f}k' if v >= 1e4 else str(round(v, 1))


def resolve_files(an, what):
    if what in an.C:
        return [s for s in an.C[what].sources if s in an.T.files], f'target {what}'
    if what in an.T.files:
        return [what], what
    fs = [p for p in an.T.files if p.startswith(what.rstrip('/') + '/')]
    if fs:
        return fs, f'directory {what}'
    fs = [p for p, f in an.T.files.items() if f.comp == what]
    if fs:
        return fs, f'component {what}'
    sys.exit(f'nothing matches {what}')


def cmd_blast(a):
    lays = layouts()
    files, label = resolve_files(lays[0], a.what)
    tus = X.affected_tus(lays[0], files)
    sp = X.spread(lays[0], tus)
    print(f"Editing {label} ({len(files)} files) recompiles {sp['tus']} TUs"
          + (f", {sp['seconds']:.0f} CPU s" if sp['seconds'] is not None else ''))
    for an in lays:
        sp = X.spread(an, tus)
        print(f'\n  {an.L.title}:')
        for d in sp['by_depth']:
            print(f"    depth {d['depth']}: {d['units']} of {d['of']} units, {d['layers']} layers   "
                  + ', '.join(f'{u} {n}' for u, n in d['top'][:4]))


def cmd_split(a):
    lays = layouts()
    an = lays[0]
    if a.what in an.C:
        for an in lays:
            r = X.split_library(an, a.what, a.depth)
            print(f"{an.L.title}: split {a.what} by {r['how']} into {len(r['pieces'])} pieces; "
                  f"cycles between pieces: {r['cycles'] or 'none'}")
            w = r['whole']['by_depth'][0]
            print(f"  whole: {r['whole']['tus']} TUs, {w['units']} units at depth {a.depth}")
            for p in r['pieces']:
                d = p['spread']['by_depth'][0]
                print(f"  {p['name']:28} {p['files']:4} files {p['spread']['tus']:5} TUs {d['units']:3} units")
        return
    r = X.split_header(an, a.what, a.k)
    if 'error' in r:
        sys.exit(r['error'])
    b, af = r['before'], r['after']
    print(f"{a.what}: {r['names']} names, {r['includers']} direct includers")
    print(f"  edit today rebuilds {b['tus']} TUs; split into {a.k}, an edit rebuilds {af['tus']} on average"
          + (f" ({b['seconds']:.0f} s -> {af['seconds']:.0f} s)" if b['seconds'] is not None else ''))
    if r['caveat']:
        print('  caveat: ' + r['caveat'])
    for p in r['pieces']:
        print(f"  piece: {p['names']:3} names, {p['direct_users']:3} users, {p['tus']:5} TUs   e.g. {', '.join(p['sample'][:4])}")
    for an in lays:
        print(f'  {an.L.title}: ' + '; '.join(
            f"depth {d['depth']} {d['units']}->" + '/'.join(str(sp['by_depth'][i]['units']) for sp in r['spread_pieces'])
            for i, d in enumerate(X.spread(an, X.affected_tus(an, [a.what]))['by_depth'])) + ' units')


def cmd_measure(a):
    os.makedirs(MEASURE_DIR, exist_ok=True)
    out = a.out or os.path.join(MEASURE_DIR, f"{time.strftime('%Y%m%d')}-{a.name}.json.gz")
    root = Layout(DEFAULT).root()
    d = capture(a.build_dir, root, out, a.note)
    n = sum(1 for t in d['tus'].values() if t['s'] is not None)
    print(f"{out}: {len(d['tus'])} TUs with deps, {n} with seconds, {len(d['symbols'])} symbol edges "
          f"({os.path.getsize(out) // 1024} KB)")


def _piece_tus(an, h, r):
    # split_header drops TU lists from its result; recompute them per piece
    full = X.split_header(an, h, len(r['pieces']), keep_tus=True)
    return [p['tu_list'] for p in full['pieces']]


def cmd_export(a):
    maps = sorted(glob.glob(os.path.join(LAYOUTS, '*.archmap')))
    out = dict(generated=time.strftime('%Y-%m-%d'), layouts=[])
    first = load(maps[0])
    secs = first.secs() or None
    for m in maps:
        an = load(m)
        t0 = time.time()
        lay = dict(title=an.L.title, description=an.L.description, rows=[[r.path, r.name, r.layer, r.ns] for r in an.L.rows],
                   depth=an.L.depth, unmapped=an.unmapped(), cuts=[])
        for k in range(0, an.L.depth + 1):
            nodes, iface, impl, cyc = an.unit_graph(k)
            s = summary(an, k, secs) if k else None
            b = an.build(k, secs)
            W = X.edge_weights(an, k, REPO) if k else {}
            keys = list(X.SCHEMES)
            lay['cuts'].append(dict(depth=k, summary=s, weights=[[x, y, [w[q] for q in keys], w['top']] for (x, y), w in W.items()],
                                    nodes=[[u, n, an.L.unit_layer(u) if k else 0] for u, n in sorted(nodes.items())],
                                    iface=[[x, y, n] for (x, y), n in iface.items()],
                                    impl=[[x, y, n] for (x, y), n in impl.items()],
                                    cycles=cyc, build=b['units'], build_total=[b['parsed_lines'], b['seconds']]))
        w = an.work(min(2, an.L.depth))
        lay['work'] = dict((k, v) for k, v in w.items() if k != 'items')
        lay['work']['items'] = w['items'][:200]
        lay['upward'] = [[s, ln, t, an.row[s].name, an.row[t].name, test] for s, ln, t, test in an.upward()][:400]
        h = an.history(REPO, min(2, an.L.depth))
        lay['history'] = {k: v for k, v in h.items() if k != 'rows'}
        lay['history']['rows'] = [r for r in h['rows'] if r['n_upward'] or r['unmapped'] or r['cross']][:150]
        lk = an.links(an.L.depth)
        out.setdefault('links', dict(pairs=[p for p in lk['pairs'] if p['kind'] != 'test'], summary=lk['summary'],
                                     unowned_sources=lk['unowned_sources']))
        lay['links'] = dict(target_unit=lk['target_unit'])
        out['layouts'].append(lay)
        print(f'{an.L.title}: {time.time() - t0:.1f}s', file=sys.stderr)
    an = first
    K = an.components()
    b = an.build(1, secs)
    out['tree'] = dict(files=len(an.T.files), lines=sum(f.lines for f in an.T.files.values()),
                       includes=len(an.edges), tus=b['tus'], parsed_lines=b['parsed_lines'], seconds=b['seconds'],
                       components=len(K['files']), comp_levels=max(K['level'].values()) + 1,
                       comp_sccs=[[len(c), c[:10]] for c in sorted(K['sccs'], key=len, reverse=True)],
                       top_headers=b['top_headers'], targets=len(an.C),
                       iface_includes=sum(1 for s, ln, t in an.edges if an.T.files[s].is_hdr))
    # level histogram: how much code sits at each Lakos level
    hist = collections.Counter()
    for c, l in K['level'].items():
        hist[l] += sum(an.T.files[p].lines for p in K['files'][c])
    out['tree']['level_lines'] = [hist[i] for i in range(max(hist) + 1)]
    # sample moves: the components the default layout most wants to move
    d = load(DEFAULT)
    w = d.work(2)
    samples = []
    for it in w['items']:
        what = it['dst'] if it['how'] == 'move down' else it['src']
        if it['how'] == 'code change' or any(s['what'] == what for s in samples):
            continue
        target = it['src'] if it['how'] == 'move down' else it['dst']
        dest = os.path.dirname(d.components()['files'][target][0])
        r = d.move(what, dest, 2)
        r['what'], r['dest'] = what, dest
        samples.append(r)
        if len(samples) >= 12:
            break
    out['moves'] = samples
    # per component, for the move calculator: what it needs below it and who needs it above
    K = first.components()
    reach = collections.Counter()
    for f in first.T.tus():
        if not f.test:
            for h in first.T.closure(f.path) | {f.path}:
                reach[h] += 1
    includers = collections.Counter()
    for s_, ln, t in first.edges:
        if first.T.files[s_].comp != first.T.files[t].comp:
            includers[first.T.files[t].comp] += 1
    lays = [load(m) for m in maps]
    comps = []
    for c, fs in sorted(K['files'].items()):
        row = [c, sum(first.T.files[p].lines for p in fs), includers[c], max(reach[p] for p in fs),
               first.tgt.get(fs[0]) or '']
        for an in lays:
            L = an.comp_layer
            lay_c = L(c)
            need = max((L(d) for d in K['adj'][c] if L(d) is not ANY), default=None)
            must = min((L(d) for d in K['radj'][c] if L(d) is not ANY), default=None)
            row.append([lay_c, need, must])
        comps.append(row)
    out['components'] = dict(layouts=[an.L.title for an in lays], rows=comps)
    out['schemes'] = X.SCHEMES
    M = measurement()
    out['measurement'] = M.meta if M else None
    if M:
        out['measured_tus'] = sum(1 for v in M.tus.values() if v['s'] is not None)
        ext = collections.Counter()
        for v in M.tus.values():
            ext.update(v['ext'])
        out['external_headers'] = ext.most_common(10)
        inner = sum(len(v['inc']) for v in M.tus.values())
        out['ext_share'] = round(100 * sum(ext.values()) / (sum(ext.values()) + inner))
    lays = layouts()
    hdrs, libs = X.biggest(lays[0], 6)
    exp = dict(headers=[], libraries=[])
    for h in hdrs:
        r = X.split_header(lays[0], h, 3)
        if 'error' in r or not r['after']['tus']:
            continue  # no usable lexical usage: nothing to show
        tus = X.affected_tus(lays[0], [h])
        pts = _piece_tus(lays[0], h, r)
        per = {an.L.title: dict(before=X.spread(an, tus)['by_depth'], pieces=[X.spread(an, t)['by_depth'] for t in pts])
               for an in lays}
        r.pop('spread_before'); r.pop('spread_pieces')
        r['layouts'] = per
        exp['headers'].append(r)
    for t in libs[:4]:
        exp['libraries'].append({an.L.title: X.split_library(an, t, min(2, an.L.depth)) for an in lays})
    out['experiments'] = exp
    json.dump(out, open(a.out, 'w'), separators=(',', ':'), default=list)
    print(f'wrote {a.out} ({os.path.getsize(a.out) // 1024} KB)', file=sys.stderr)


def main():
    p = argparse.ArgumentParser(prog='archmap', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    def sp(name, f, **kw):
        s = sub.add_parser(name, **kw)
        s.set_defaults(f=f)
        s.add_argument('--map', default=DEFAULT)
        s.add_argument('--depth', type=int, default=2)
        return s
    sp('check', cmd_check).add_argument('--strict', action='store_true')
    sp('compare', cmd_compare).add_argument('maps', nargs='*')
    sp('work', cmd_work)
    s = sp('move', cmd_move); s.add_argument('what'); s.add_argument('dest'); s.add_argument('--json', action='store_true')
    s = sp('links', cmd_links); s.add_argument('--build'); s.add_argument('-v', '--verbose', action='store_true')
    sp('build', cmd_build).add_argument('--build')
    s = sp('history', cmd_history); s.add_argument('--limit', type=int); s.add_argument('-v', '--verbose', action='store_true')
    s = sp('derive', cmd_derive); s.add_argument('--bands', type=int, default=4); s.add_argument('--dir-depth', type=int)
    s.add_argument('--as-is', action='store_true', help='name every directory by its path, no layers')
    s = sp('weights', cmd_weights); s.add_argument('--by', default='parsed_lines', choices=list(X.SCHEMES)); s.add_argument('--top', type=int, default=40)
    s = sp('blast', cmd_blast); s.add_argument('what')
    s = sp('split', cmd_split); s.add_argument('what'); s.add_argument('-k', type=int, default=3)
    s = sp('measure', cmd_measure); s.add_argument('build_dir'); s.add_argument('out', nargs='?')
    s.add_argument('--name', default='linux-gcc-headless'); s.add_argument('--note', default='')
    s = sp('export', cmd_export); s.add_argument('out'); s.add_argument('--build')
    p.add_argument('--no-measure', action='store_true', help='ignore captured build measurements')
    a = p.parse_args()
    global USE_MEASURE
    USE_MEASURE = not a.no_measure
    return a.f(a) or 0


if __name__ == '__main__':
    sys.exit(main())
