import usb.core, time, sys
def snap():
    s=set()
    for d in usb.core.find(find_all=True):
        try: s.add((hex(d.idVendor),hex(d.idProduct),d.bus,d.address))
        except Exception: pass
    return s
prev=snap(); end=time.time()+float(sys.argv[1]); print('watching', flush=True)
while time.time()<end:
    cur=snap()
    for x in sorted(cur-prev): print(time.strftime('%H:%M:%S'),'ADDED',x,flush=True)
    for x in sorted(prev-cur): print(time.strftime('%H:%M:%S'),'REMOVED',x,flush=True)
    prev=cur; time.sleep(0.3)
