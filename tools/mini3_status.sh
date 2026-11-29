#!/bin/sh
# One-line Mini 3 status from the web UI (mujina-ui /api/state).
HOST=${MINI3_HOST:-192.168.1.199}
curl -s --max-time 5 "http://$HOST/api/state" | python3 -c "
import sys, json, time
s = json.load(sys.stdin)['snapshot']; b = s['boards'][0]
t = {x['name']: x['temperature_c'] for x in b['temperatures']}
p = b['powers'][0] if b['powers'] else {}
f = lambda v: '-' if v is None else round(v, 1)
print(time.strftime('%H:%M:%S'), 'hash', round(b['threads'][0]['hashrate'] / 1e12, 1), 'TH/s | shares', s.get('shares_submitted'),
      '| P', p.get('power_w'), 'W | intake', f(t.get('intake')), 'chip', f(t.get('chip-max')), 'hb', f(t.get('hashboard')),
      '| fan', b['fans'][0]['rpm'], '| active', b['threads'][0]['is_active'])"
