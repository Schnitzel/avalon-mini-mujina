import sys, zipfile, re, numpy as np, collections
z = zipfile.ZipFile(sys.argv[1]); meta = z.read('metadata').decode()
names = sorted([n for n in z.namelist() if n.startswith('logic-1')], key=lambda n: int(n.split('-')[-1]) if n.split('-')[-1].isdigit() else 0)
a = np.frombuffer(b''.join(z.read(n) for n in names), dtype=np.uint16)
start = int(sys.argv[2]) if len(sys.argv) > 2 else 0
for ch in map(int, sys.argv[3].split(',')) if len(sys.argv) > 3 else [0, 2]:
    b = ((a[start:] >> ch) & 1).astype(np.int8)
    e = np.flatnonzero(np.diff(b))
    w = np.diff(e)
    c = collections.Counter(w.tolist())
    print(f'D{ch}: edges={len(e)} first_edge_t={(start+e[0])/1e7 if len(e) else None:.4f}s last_edge_t={(start+e[-1])/1e7 if len(e) else 0:.4f}s')
    print('  smallest widths (samples:count):', sorted(c.items())[:12])
