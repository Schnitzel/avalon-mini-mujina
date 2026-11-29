import struct, sys, usb.core
from k230_flash.burners import K230UBOOTBurner
from k230_flash.usb_utils import find_device, init_device, detect_device_type
sys.path.insert(0, '.')
from k230_dump import pkt, parse, KBURN_CMD_READ_LBA, PACKET_SIZE
dev, port = find_device(); init_device(dev); print('stage', detect_device_type(dev))
b = K230UBOOTBurner(dev, "SPI_NAND"); b.probe(); cap = b.get_capacity(); print('cap', cap, 'in_chunk', b.in_chunk_size)
for off, size in [(0x0, 2048), (0x100000, 2048), (0x1e00000, 4096), (0xc800000, 131072)]:
    try:
        b.dev.write(b.ep_out, pkt(KBURN_CMD_READ_LBA, struct.pack('<QQ', off, size)), timeout=3000)
        r = parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=3000)); print(hex(off), size, 'start:', hex(r[0]), r[1], r[2])
        r2 = parse(b.dev.read(b.ep_in, min(size, b.in_chunk_size) + 6, timeout=5000)); print('   chunk:', hex(r2[0]), r2[1], len(r2[2]), r2[2][:32])
        if r2[1] == 1:
            rest = size - len(r2[2])
            while rest > 0:
                r3 = parse(b.dev.read(b.ep_in, min(rest, b.in_chunk_size) + 6, timeout=5000)); rest -= len(r3[2])
            print('   end:', parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=3000)))
    except Exception as e:
        print(hex(off), 'EXC', e)
