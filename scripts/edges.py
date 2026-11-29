import sys, zipfile, re
z = zipfile.ZipFile(sys.argv[1])
meta = z.read('metadata').decode()
print(meta)
unit = int(re.search(r'unitsize=(\d+)', meta).group(1))
rate = meta  # informational
names = sorted([n for n in z.namelist() if n.startswith('logic-1')], key=lambda n: int(n.split('-')[-1]) if n.split('-')[-1].isdigit() else 0)
data = b''.join(z.read(n) for n in names)
try:
    import numpy as np
    a = np.frombuffer(data, dtype=np.uint8 if unit == 1 else np.uint16)
    n = len(a)
    print('samples', n)
    for ch in range(8 * unit):
        b = (a >> ch) & 1
        if not b.any() and False: pass
        d = np.flatnonzero(np.diff(b))
        hi = b.mean()
        first = d[:3].tolist()
        minw = int(np.diff(d).min()) if len(d) > 2 else None
        print(f'D{ch}: start={int(b[0])} high={hi:.3f} edges={len(d)} first_edges={first} min_pulse_samples={minw}')
except ImportError:
    print('no numpy')
