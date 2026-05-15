import pymcprotocol, datetime

plc = pymcprotocol.Type3E()
plc.connect("192.168.1.20", 1025)
raw  = plc.batchread_wordunits(headdevice="D47", readsize=1)[0]
bits = plc.batchread_bitunits(headdevice="M12", readsize=2)
mm   = raw / 10000
lh_ng, rh_ng = bits[0], bits[1]
print(f"{datetime.datetime.now().isoformat()}  D47={raw}  {mm:.3f}mm  M12(LH-NG)={lh_ng}  M13(RH-NG)={rh_ng}")
plc.close()
