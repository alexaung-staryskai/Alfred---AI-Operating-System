#!/usr/bin/env python3
"""Stand-in for aios-net in tests and desk pictures: a wired card and a Wi-Fi card, state kept in a file."""
import json, os, sys
f = os.environ.get("FAKE_NET_STATE", "/tmp/fake-net.json")
st = {"wired_up": True, "auto": True, "radio": True, "wifi": ""}
if os.path.exists(f):
    st.update(json.load(open(f)))
act, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
out = {"ok": True}
if act == "status":
    out = {"ok": True, "wired": [{"device": "enp0s1", "state": "connected" if st["wired_up"] else "disconnected", "connected": st["wired_up"],
                                  "cable": True, "ip": "192.168.64.7" if st["wired_up"] else "", "connection": "Wired"}],
           "wifi": [{"device": "wlan0", "state": "connected" if st["wifi"] else "disconnected", "connected": bool(st["wifi"]), "ssid": st["wifi"]}],
           "wifi_radio": st["radio"], "wired_autojoin": st["auto"], "internet": "full" if st["wired_up"] or st["wifi"] else "none"}
elif act == "wifi-scan":
    out = {"ok": True, "networks": [{"ssid": "Home 5G", "signal": 82, "secure": True, "in_use": st["wifi"] == "Home 5G", "saved": True},
                                    {"ssid": "Cafe Guest", "signal": 54, "secure": False, "in_use": False, "saved": False},
                                    {"ssid": "Office", "signal": 31, "secure": True, "in_use": False, "saved": False}]}
elif act == "wifi-connect":
    st["wifi"] = rest[0]
elif act == "wifi-radio":
    st["radio"] = rest == ["on"]
elif act == "wired-autojoin":
    st["auto"] = rest == ["on"]
elif act in ("wired-up", "wired-down"):
    st["wired_up"] = act == "wired-up"
json.dump(st, open(f, "w"))
print(json.dumps(out))
