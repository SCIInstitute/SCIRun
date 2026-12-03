"""Weighted edges and split/blast-radius experiments over an Analysis."""
import collections, itertools, os, re
from .analysis import git_commits, sccs
from .layout import ANY, cut
from .model import HDR

# Every scheme answers "how heavy is the dependency A -> B?" differently.
SCHEMES = {
    'include_lines': '#include lines from A to B',
    'src_files': 'files in A to edit to cut the edge',
    'headers_used': 'distinct B headers A includes directly',
    'iface_lines': '#include lines in A headers (leak to whoever includes A)',
    'tus_coupled': 'A translation units that recompile when a B header changes',
    'seconds_coupled': 'compile seconds of those TUs (measured)',
    'parsed_lines': 'lines of B headers parsed while compiling A',
    'symbols': 'symbols A objects take from B objects (nm, measured)',
    'declared_link': 'A has a TARGET_LINK_LIBRARIES entry into B (0/1)',
    'cochange': 'commits touching both A and B',
    'crossing': 'commits adding an #include from A to B',
}


def edge_weights(an, depth, repo=None):
    """{(A, B): {scheme: value, 'top': [[src:line, dst], ...]}} for production edges at a cut."""
    T = an.T
    U = {p: an.unit(p, depth) for p in T.files}
    W = collections.defaultdict(lambda: collections.Counter())
    files, used, top = collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(list)
    for s, ln, t in an.edges:
        if T.files[s].test:
            continue
        a, b = U[s], U[t]
        if not a or not b or a == b:
            continue
        w = W[(a, b)]
        w['include_lines'] += 1
        files[(a, b)].add(s); used[(a, b)].add(t)
        if T.files[s].is_hdr:
            w['iface_lines'] += 1
        if len(top[(a, b)]) < 4:
            top[(a, b)].append([f'{s}:{ln}', t])
    secs = an.secs()
    for f in an.prod_tus():
        a = U[f.path]
        seen = set()
        for h in an.tu_closure(f.path):
            b = U.get(h)
            if b and a and b != a:
                W[(a, b)]['parsed_lines'] += T.files[h].lines
                seen.add(b)
        for b in seen:
            W[(a, b)]['tus_coupled'] += 1
            W[(a, b)]['seconds_coupled'] += secs.get(f.path, 0)
    if an.M:
        for (x, y), n in an.M.symbols.items():
            a, b = U.get(x), U.get(y)
            if a and b and a != b:
                W[(a, b)]['symbols'] += n
    for t in an.C.values():
        if t.kind == 'test':
            continue
        ua = {U.get(s) for s in t.sources} - {None}
        for l in t.links:
            for a in ua:
                for b in {U.get(s) for s in an.C[l].sources} - {None}:
                    if a != b and (a, b) in W:
                        W[(a, b)]['declared_link'] = 1
    if repo:
        for c in git_commits(repo, T.root, tuple(sorted(T.skip))):
            us = {an.unit(f, depth) if f in T.files else _unit_of_path(an, f, depth) for f in c['touched']} - {None}
            for a, b in itertools.permutations(us, 2):
                if (a, b) in W:
                    W[(a, b)]['cochange'] += 1
            cross = set()
            for f, adds in c['add'].items():
                for t in adds - c['rem'][f]:
                    a, b = _unit_of_path(an, f, depth), _unit_of_path(an, t, depth)
                    if a and b and a != b and (a, b) in W:
                        cross.add((a, b))
            for e in cross:
                W[e]['crossing'] += 1
    out = {}
    for e, w in W.items():
        if not w['include_lines'] and not w['symbols']:
            continue
        w['src_files'] = len(files[e]); w['headers_used'] = len(used[e])
        w['seconds_coupled'] = round(w['seconds_coupled'], 1)
        out[e] = dict({k: w.get(k, 0) for k in SCHEMES}, top=top[e])
    return out


def _unit_of_path(an, path, depth):
    from .model import prod_dir
    r = an.L.owner(prod_dir(os.path.dirname(path)))
    return cut(r.name, depth) if r else None


# ------------------------------------------------------------------ blast radius

def _includers(an):
    inv = collections.defaultdict(set)
    for s, ln, t in an.edges:
        inv[t].add(s)
    return inv


def affected_tus(an, files):
    """Production TUs that recompile when any of these files change."""
    fs = set(files)
    return [f.path for f in an.prod_tus() if f.path in fs or fs & an.tu_closure(f.path)]


def spread(an, tus, depths=None):
    """How far a set of TUs reaches in this layout: units and layers per depth."""
    secs = an.secs()
    out = dict(tus=len(tus), seconds=round(sum(secs.get(t, 0) for t in tus), 1) if secs else None, by_depth=[])
    for k in depths or range(1, an.L.depth + 1):
        us = collections.Counter(an.unit(t, k) for t in tus)
        us.pop(None, None)
        layers = {an.layer(t) for t in tus} - {ANY}
        out['by_depth'].append(dict(depth=k, units=len(us), of=len({an.unit(p, k) for p in an.T.files} - {None}),
                                    layers=len(layers), top=us.most_common(6)))
    return out


DECL = re.compile(r'^\s*(?:template\s*<[^;{]*>\s*)?(?:class|struct|enum(?:\s+class)?|union)\s+(?:SCISHARE\s+|\w+_SHARE\s+|[A-Z_]+\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?[:{]', re.M)
ALIAS = re.compile(r'^\s*(?:typedef\s[^;]*?\b([A-Za-z_]\w*)\s*;|using\s+([A-Za-z_]\w*)\s*=)', re.M)
FUNC = re.compile(r'^\s*(?:SCISHARE\s+|[A-Z_]+SHARE\s+)?(?:inline\s+|static\s+|extern\s+)*[\w:<>,\s\*&]+?\s([A-Za-z_]\w*)\s*\([^;{]*\)\s*(?:const\s*)?[;{]', re.M)


def declared_names(text):
    names = set(DECL.findall(text))
    for a, b in ALIAS.findall(text):
        names.add(a or b)
    for n in FUNC.findall(text):
        if n not in ('if', 'for', 'while', 'switch', 'return', 'sizeof', 'operator'):
            names.add(n)
    return {n for n in names if len(n) > 3 and n not in STD and (n[0].isupper() or '_' in n or any(c.isupper() for c in n[1:]))}


STD = {'complex', 'vector', 'string', 'size_t', 'value_type', 'iterator', 'const_iterator', 'reference', 'pointer',
       'size_type', 'difference_type', 'type', 'Type', 'Base', 'Self', 'Impl', 'Data'}


def split_header(an, header, k=3, keep_tus=False):
    """Simulate splitting a header into k pieces by which names its includers use.

    Usage is lexical: an includer uses a name if the word appears in it. Pieces are
    grown greedily from names with the most similar sets of users. Rebuild cost after the
    split is the average over pieces, weighted by how many names each holds, assuming an
    edit is equally likely to touch any name."""
    T = an.T
    text = open(os.path.join(T.root, header), errors='ignore').read()
    names = declared_names(text)
    inv = _includers(an)
    direct = sorted(inv[header])
    if not names or not direct:
        return dict(header=header, names=len(names), error='no declared names or no includers')
    words = {}
    for f in direct:
        words[f] = set(re.findall(r'[A-Za-z_]\w*', open(os.path.join(T.root, f), errors='ignore').read())) & names
    users = {n: frozenset(f for f in direct if n in words[f]) for n in names}
    before = affected_tus(an, [header])
    secs = an.secs()
    bit = {}  # direct includer -> bitset of affected TUs that read it
    for i, t in enumerate(before):
        cl = an.tu_closure(t) | {t}
        for f in direct:
            if f in cl:
                bit[f] = bit.get(f, 0) | (1 << i)
    reach = lambda fs: bin(sum_or(bit.get(f, 0) for f in fs)).count('1')
    # start from names that share the same users, then merge whichever pair adds the
    # least expected rebuild cost, sum(names_p * tus_p), until k pieces remain
    by_users = collections.defaultdict(set)
    for n, us in users.items():
        by_users[us].add(n)
    groups = [[ns, set(us), reach(us)] for us, ns in by_users.items()]
    while len(groups) > k:
        best, bi = None, None
        for i, j in itertools.combinations(range(len(groups)), 2):
            gi, gj = groups[i], groups[j]
            t = reach(gi[1] | gj[1])
            d = (len(gi[0]) + len(gj[0])) * t - len(gi[0]) * gi[2] - len(gj[0]) * gj[2]
            if best is None or d < best:
                best, bi = d, (i, j, t)
        i, j, t = bi
        groups[i] = [groups[i][0] | groups[j][0], groups[i][1] | groups[j][1], t]
        groups.pop(j)
    pieces = []
    for ns, us, _ in sorted(groups, key=lambda g: -len(g[0])):
        hit = [t for i, t in enumerate(before) if sum_or(bit.get(f, 0) for f in us) >> i & 1]
        pieces.append(dict(names=len(ns), sample=sorted(ns)[:6], direct_users=len(us), tus=len(hit),
                           seconds=round(sum(secs.get(t, 0) for t in hit), 1) if secs else None, tu_list=hit))
    total = sum(p['names'] for p in pieces)
    exp_tus = sum(p['tus'] * p['names'] for p in pieces) / total
    exp_secs = sum((p['seconds'] or 0) * p['names'] for p in pieces) / total if secs else None
    unused = [f for f in direct if not words[f]]
    caveat = ('no includer names any declaration: usage is probably through macros, so the split cannot be judged'
              if len(unused) == len(direct) else
              f'{len(unused)} of {len(direct)} includers name nothing in it (macros, or a stale include)' if unused else '')
    return dict(header=header, caveat=caveat, names=len(names), includers=len(direct), unused_includers=len(unused),
                before=dict(tus=len(before), seconds=round(sum(secs.get(t, 0) for t in before), 1) if secs else None),
                after=dict(tus=round(exp_tus), seconds=round(exp_secs, 1) if exp_secs is not None else None),
                pieces=pieces if keep_tus else [{k: v for k, v in p.items() if k != 'tu_list'} for p in pieces],
                spread_before=spread(an, before), spread_pieces=[spread(an, p['tu_list']) for p in pieces])


def sum_or(xs):
    r = 0
    for x in xs:
        r |= x
    return r


def split_library(an, target, depth=2):
    """Simulate splitting a CMake target along its subdirectories (or, if flat, its
    Lakos level bands). Reports pieces, edges between them, and whether they cycle."""
    t = an.C[target]
    srcs = sorted(s for s in t.sources if s in an.T.files)
    base = t.dir
    piece = {}
    sub = {s: '/'.join(os.path.relpath(os.path.dirname(s), base).split('/')[:1]) for s in srcs}
    if len(set(sub.values())) > 1:
        piece = {s: sub[s] if sub[s] != '.' else '(top)' for s in srcs}
        how = 'subdirectories'
    else:
        K = an.components()
        lv = {s: K['level'].get(an.T.files[s].comp, 0) for s in srcs}
        qs = sorted(set(lv.values()))
        cuts = [qs[int(i * len(qs) / 3)] for i in range(3)] if len(qs) >= 3 else qs
        piece = {s: f'level {max(c for c in cuts if c <= lv[s])}+' for s in srcs}
        how = 'Lakos level bands'
    inner = collections.Counter()
    for s, ln, d in an.edges:
        if s in piece and d in piece and piece[s] != piece[d]:
            inner[(piece[s], piece[d])] += 1
    adj = collections.defaultdict(set)
    for a, b in inner:
        adj[a].add(b)
    cyc = [c for c in sccs(set(piece.values()), adj) if len(c) > 1]
    inv = _includers(an)
    pieces = []
    for name in sorted(set(piece.values())):
        fs = [s for s in srcs if piece[s] == name]
        outside = {x for s in fs for x in inv[s] if x not in piece}
        tus = affected_tus(an, [s for s in fs if s.endswith(HDR)])
        pieces.append(dict(name=name, files=len(fs), lines=sum(an.T.files[s].lines for s in fs),
                           outside_includers=len(outside), spread=spread(an, tus, [depth])))
    whole = affected_tus(an, [s for s in srcs if s.endswith(HDR)])
    return dict(target=target, how=how, files=len(srcs), pieces=pieces,
                edges=[[a, b, n] for (a, b), n in inner.items()], cycles=cyc, whole=spread(an, whole, [depth]))


def biggest(an, n=6):
    """Candidates worth splitting: headers with the widest rebuild reach and the
    libraries with the most compile time (measured) or parsed lines."""
    reach = collections.Counter()
    for f in an.prod_tus():
        for h in an.tu_closure(f.path):
            reach[h] += 1
    secs = an.secs()
    tl = collections.Counter()
    for t in an.C.values():
        if t.kind != 'lib':
            continue
        for s in t.sources:
            if s in an.T.files and not s.endswith(HDR):
                tl[t.name] += secs.get(s, 0) if secs else an.T.files[s].lines
    # headers by rebuild work they cause: reach x size, and with enough names to split
    cost = {h: c * an.T.files[h].lines for h, c in reach.items()}
    hdrs = []
    for h in sorted(cost, key=cost.get, reverse=True):
        if len(hdrs) >= n:
            break
        if len(declared_names(open(os.path.join(an.T.root, h), errors='ignore').read())) >= 8:
            hdrs.append(h)
    return hdrs, [t for t, _ in tl.most_common(n)]
