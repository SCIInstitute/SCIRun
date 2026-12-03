#!/usr/bin/env python3
"""Check a C++ source tree against a flat physical->logical architecture map.

The map (see docs/architecture/scirun.archmap) has one row per directory prefix:

    <path-prefix>  <logical.dotted.name>  <layer>  [<namespace>]

The longest matching prefix owns a directory. Dotted names are the repo
slider: cut them at depth 1 for a few repos, deeper for finer components.

Checks, from #include edges between mapped directories:
  unmapped  source directories no row claims
  upward    an include into a higher layer
  cycles    strongly connected logical components, at every cut depth
  tests     test directories reaching above their own layer (reported, not fatal)

Usage:
  scripts/archmap.py                        # report for SCIRun
  scripts/archmap.py --strict               # nonzero exit on any violation (CI)
  scripts/archmap.py --cut 1                # list the repos a depth-1 cut makes
  scripts/archmap.py --json out.json        # graph data for every cut, physical and logical
"""
import argparse, collections, json, os, re, sys

SRC_EXT = ('.h', '.hh', '.hpp', '.hxx', '.c', '.cc', '.cpp', '.cxx')
TEST_DIRS = {'Tests', 'Test', 'tests', 'test', 'UnitTests'}


def parse_map(path):
    rows, meta = [], {}
    for n, line in enumerate(open(path), 1):
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        if line.startswith('@'):
            k, _, v = line[1:].partition(' ')
            meta[k] = v.split()
            continue
        f = line.split()
        if len(f) < 3:
            sys.exit(f'{path}:{n}: need <path> <logical> <layer> [namespace]')
        rows.append(dict(path=f[0].rstrip('/'), name=f[1], layer=int(f[2]),
                         ns=f[3] if len(f) > 3 else '', line=n))
    rows.sort(key=lambda r: -len(r['path']))
    return rows, meta


def owner(rows, d):
    for r in rows:
        if d == r['path'] or d.startswith(r['path'] + '/'):
            return r
    return None


def prod_dir(d):
    """Strip test segments so Core/Datatypes/Tests maps with Core/Datatypes."""
    parts = d.split('/')
    keep = [p for p in parts if p not in TEST_DIRS]
    return '/'.join(keep), len(keep) != len(parts)


def scan(root, skip):
    roots = [e for e in os.listdir(root)
             if os.path.isdir(os.path.join(root, e)) and e not in skip]
    inc = re.compile(r'^\s*#\s*include\s*[<"]((?:%s)/[^>"]+)[>"]' % '|'.join(map(re.escape, roots)))
    loc, nfiles = collections.Counter(), collections.Counter()
    edges = collections.defaultdict(lambda: [0, None])  # (src,dst) -> [count, example]
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, '/')
        if rel.split('/')[0] in skip:
            ds[:] = []
            continue
        for f in fs:
            if not f.endswith(SRC_EXT):
                continue
            p = os.path.join(d, f)
            with open(p, errors='ignore') as fh:
                for ln, text in enumerate(fh, 1):
                    loc[rel] += 1
                    m = inc.match(text)
                    if m:
                        tgt = os.path.dirname(m.group(1))
                        if tgt != rel and os.path.isdir(os.path.join(root, tgt)):
                            e = edges[(rel, tgt)]
                            e[0] += 1
                            e[1] = e[1] or f'{rel}/{f}:{ln}'
            nfiles[rel] += 1
    return loc, nfiles, edges


def sccs(nodes, adj):
    index, low, stack, on, out, c = {}, {}, [], set(), [], [0]

    def visit(v):  # iterative Tarjan: deep trees blow Python's recursion limit
        work = [(v, iter(sorted(adj.get(v, ()))))]
        index[v] = low[v] = c[0]; c[0] += 1; stack.append(v); on.add(v)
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
                    if len(comp) > 1:
                        out.append(sorted(comp))
    for v in sorted(nodes):
        if v not in index:
            visit(v)
    return out


def cut(name, k):
    return '.'.join(name.split('.')[:k]) if k else '(mono)'


def graph_at(units, weights, edges_w):
    """units: dir->unit name. Returns nodes, weighted unit edges, cycles."""
    nodes = collections.Counter()
    for d, u in units.items():
        nodes[u] += weights.get(d, 0)
    ue = collections.Counter()
    for (a, b), n in edges_w.items():
        ua, ub = units.get(a), units.get(b)
        if ua and ub and ua != ub:
            ue[(ua, ub)] += n
    adj = collections.defaultdict(set)
    for a, b in ue:
        adj[a].add(b)
    return nodes, ue, sccs(nodes, adj)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--map', default=os.path.join(here, '..', 'docs', 'architecture', 'scirun.archmap'))
    ap.add_argument('--root', help='source root; default from the map\'s @root line')
    ap.add_argument('--strict', action='store_true', help='exit 1 on unmapped dirs, upward includes or cycles')
    ap.add_argument('--cut', type=int, help='print the components a cut at this depth makes')
    ap.add_argument('--json', help='write graph data for every cut to this file')
    a = ap.parse_args()

    rows, meta = parse_map(a.map)
    root = a.root or os.path.normpath(os.path.join(os.path.dirname(a.map), meta.get('root', ['.'])[0]))
    loc, nfiles, raw = scan(root, set(meta.get('skip', [])))

    layer_of = {}
    for r in rows:
        if layer_of.setdefault(r['name'], r['layer']) != r['layer']:
            sys.exit(f"map line {r['line']}: {r['name']} has two layers")

    units, unmapped, is_test = {}, [], {}
    for d in loc:
        pd, t = prod_dir(d)
        r = owner(rows, pd)
        is_test[d] = t
        if r:
            units[d] = r['name']
        else:
            unmapped.append(d)

    prod = {k: v[0] for k, v in raw.items() if not is_test.get(k[0])}
    upward, tests = collections.defaultdict(list), collections.defaultdict(list)
    for (s, t), (n, ex) in sorted(raw.items()):
        us, ut = units.get(s), units.get(t)
        if not us or not ut or layer_of[ut] <= layer_of[us]:
            continue
        (tests if is_test[s] else upward)[(us, ut)].append((s, t, n, ex))

    depth = max(len(r['name'].split('.')) for r in rows)
    status = 0
    print(f'{len(loc)} source dirs, {sum(loc.values())} lines, {len(raw)} include edges between dirs')
    print(f'{len(rows)} map rows, {len(layer_of)} logical names, depth {depth}\n')

    if unmapped:
        status = 1
        print(f'UNMAPPED ({len(unmapped)}):')
        for d in sorted(unmapped):
            print(f'  {d}')
        print()

    print(f'UPWARD INCLUDES ({sum(len(v) for v in upward.values())} dir pairs):')
    for (us, ut), lst in sorted(upward.items(), key=lambda kv: (layer_of[kv[0][0]], kv[0])):
        status = 1
        print(f'  {us} [L{layer_of[us]}] -> {ut} [L{layer_of[ut]}]')
        for s, t, n, ex in lst:
            print(f'      {s} -> {t}  x{n}  e.g. {ex}')
    print()

    print('CYCLES by cut depth:')
    for k in range(1, depth + 1):
        u = {d: cut(n, k) for d, n in units.items()}
        nodes, ue, cyc = graph_at(u, loc, prod)
        print(f'  depth {k}: {len(nodes)} components, {len(ue)} edges, {len(cyc)} cycles')
        for c in cyc:
            status = 1
            print('     ' + ' <-> '.join(c))
    print()

    if tests:
        print('TEST REACH-UP (tests that need a higher layer to build; informational):')
        for (us, ut), lst in sorted(tests.items()):
            print(f'  {us} tests -> {ut}  x{sum(x[2] for x in lst)}')
        print()

    if a.cut is not None:
        u = {d: cut(n, a.cut) for d, n in units.items()}
        nodes, ue, _ = graph_at(u, loc, prod)
        print(f'CUT {a.cut}:')
        for name, lines in sorted(nodes.items()):
            deps = sorted({b for (x, b) in ue if x == name})
            print(f'  {name:40} {lines:>8} lines  -> {", ".join(deps) or "-"}')

    if a.json:
        out = {'physical': [], 'logical': [], 'upward': [], 'tests': []}
        maxd = max(len(d.split('/')) for d in loc)
        for k in range(0, maxd + 1):  # naive cut: every directory at depth k is a repo
            u = {d: ('/'.join(prod_dir(d)[0].split('/')[:k]) or '(mono)') for d in loc}
            nodes, ue, cyc = graph_at(u, loc, prod)
            out['physical'].append(dict(depth=k, nodes=nodes, edges=[[x, y, n] for (x, y), n in ue.items()], cycles=cyc))
        for k in range(0, depth + 1):
            u = {d: cut(n, k) for d, n in units.items()}
            nodes, ue, cyc = graph_at(u, loc, prod)
            out['logical'].append(dict(depth=k, nodes=nodes, edges=[[x, y, n] for (x, y), n in ue.items()], cycles=cyc,
                                       layers={n: min(l for m, l in layer_of.items() if cut(m, k) == n) for n in nodes}))
        out['upward'] = [[us, ut, s, t, n, ex] for (us, ut), lst in upward.items() for s, t, n, ex in lst]
        out['tests'] = [[us, ut, sum(x[2] for x in lst)] for (us, ut), lst in tests.items()]
        out['rows'] = [[r['path'], r['name'], r['layer'], r['ns']] for r in sorted(rows, key=lambda r: r['line'])]
        json.dump(out, open(a.json, 'w'), indent=1)

    return status if a.strict else 0


if __name__ == '__main__':
    sys.exit(main())
