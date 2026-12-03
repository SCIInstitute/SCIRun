"""A layout: the flat physical->logical map file."""
import os, sys

ANY = None  # layer '*': no layering constraint, only cycles are checked


class Row:
    __slots__ = ('path', 'name', 'layer', 'ns', 'line')

    def __init__(self, path, name, layer, ns, line):
        self.path, self.name, self.layer, self.ns, self.line = path, name, layer, ns, line


class Layout:
    def __init__(self, path):
        self.file = path
        self.title = os.path.splitext(os.path.basename(path))[0]
        self.meta, rows = {}, []
        for n, line in enumerate(open(path), 1):
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            if line.startswith('@'):
                k, _, v = line[1:].partition(' ')
                self.meta[k] = v.split()
                continue
            f = line.split()
            if len(f) < 3:
                sys.exit(f'{path}:{n}: need <path> <logical> <layer> [namespace]')
            layer = ANY if f[2] == '*' else int(f[2])
            rows.append(Row(f[0].rstrip('/'), f[1], layer, f[3] if len(f) > 3 else '', n))
        self.rows = rows
        self._by_len = sorted(rows, key=lambda r: -len(r.path))
        self.depth = max(len(r.name.split('.')) for r in rows)
        self.layer = {}
        for r in rows:
            if self.layer.setdefault(r.name, r.layer) != r.layer:
                sys.exit(f'{path}:{r.line}: {r.name} has two layers')
        self._own = {}
        if 'description' in self.meta:
            self.description = ' '.join(self.meta['description'])
        else:
            self.description = ''

    def root(self):
        return os.path.normpath(os.path.join(os.path.dirname(self.file), self.meta.get('root', ['.'])[0]))

    def skip(self):
        return self.meta.get('skip', [])

    def owner(self, d):
        """Longest-prefix row for a production directory, or None."""
        if d in self._own:
            return self._own[d]
        hit = None
        for r in self._by_len:
            if r.path == '.' or d == r.path or d.startswith(r.path + '/'):
                hit = r
                break
        self._own[d] = hit
        return hit

    def unit(self, d, depth):
        r = self.owner(d)
        return cut(r.name, depth) if r else None

    def unit_layer(self, u):
        """Lowest constrained layer among names under a cut; ANY if none."""
        ls = [l for n, l in self.layer.items() if (n == u or n.startswith(u + '.') or u == '(mono)') and l is not ANY]
        return min(ls) if ls else ANY


def cut(name, k):
    return '.'.join(name.split('.')[:k]) if k else '(mono)'
