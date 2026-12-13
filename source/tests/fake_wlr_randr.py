#!/usr/bin/env python3
# Stand-in for wlr-randr in the tests: one screen, four modes; state kept in a JSON file.
import json,os,sys
st=os.environ.get('FAKE_WLR_STATE','/tmp/fakewlr.json')
s=json.load(open(st)) if os.path.exists(st) else {"mode":"1280x800","scale":1.0}
a=sys.argv[1:]
if a:
    if '--mode' in a:
        m=a[a.index('--mode')+1].split('@')[0]
        if m not in ('2560x1600','1920x1080','1280x800','1024x768'): print('unknown mode',file=sys.stderr); sys.exit(1)
        s['mode']=m
    if '--scale' in a: s['scale']=float(a[a.index('--scale')+1])
    json.dump(s,open(st,'w')); sys.exit(0)
print('Virtual-1 "QEMU Monitor"\n  Enabled: yes\n  Modes:')
for m,hz in (('1280x800','74.993000'),('2560x1600','59.987000'),('1920x1080','60.000000'),('1024x768','75.029000')):
    fl=[]
    if m=='1280x800': fl.append('preferred')
    if m==s['mode']: fl.append('current')
    print(f'    {m} px, {hz} Hz'+(f' ({", ".join(fl)})' if fl else ''))
print(f'  Position: 0,0\n  Transform: normal\n  Scale: {s["scale"]:.6f}')
