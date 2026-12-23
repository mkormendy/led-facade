#!/usr/bin/env python3
"""Rockface local WLED pixel counter. Python 3 standard library only."""
import argparse, html, ipaddress, json, os, re, secrets, socket, struct, sys, threading, time, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT = "quad1.local"
NETWORKS = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
TOKEN = secrets.token_urlsafe(18)
BOOT_ID = secrets.token_hex(8)
SCRIPT_PATH = Path(__file__).resolve()
def local_host(host):
    host = str(host).strip()
    if not host or len(host)>253 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-" for c in host):
        raise ValueError("Enter a local IPv4 address or .local hostname.")
    if not host.endswith(".local"):
        ipaddress.IPv4Address(host)
    ip = ipaddress.IPv4Address(socket.gethostbyname(host))
    if not any(ip in net for net in NETWORKS): raise ValueError("Only private LAN controllers are supported.")
    return str(ip)
def read_wled(ip, path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open("http://"+ip+path, timeout=3) as r:
        return json.loads(r.read(512000))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def make_frame(total,start,length,number,reverse,mode,level,column_start=1,turn_count=0,preview_next=False,established_end=0,hidden_pixels=()):
    if not (1<=total<=8192 and 0<=start<total and 1<=length<=total-start and 1<=number<=length):
        raise ValueError("Pixel or panel range is outside the configured controller count.")
    if not 0<=level<=100: raise ValueError("Brightness must be 0–100%.")
    if mode not in ("single","cumulative","column","off"): raise ValueError("Invalid mode.")
    if mode=="column" and not 1<=column_start<=number:
        raise ValueError("Invalid active column start.")
    if mode=="column" and not 0<=turn_count<=length-number:
        raise ValueError("Junction exceeds the configured output length.")
    if not 0<=established_end<=length or any(not isinstance(n,int) or not 1<=n<=length for n in hidden_pixels):
        raise ValueError("Invalid established or hidden pixel addresses.")
    hidden=set(hidden_pixels)
    frame=bytearray(total*3)
    if mode=="off": return frame
    intensity=round(level*255/100)
    if mode=="column":
        lit=set(range(1,established_end+1)) | set(range(column_start,number+1))
    else:
        lit=range(1,number+1) if mode=="cumulative" else [number]
    for n in lit:
        i=start+(length-n if reverse else n-1)
        color=(intensity,0,0) if n in hidden else ((intensity,intensity,intensity) if n==number else (0,intensity,0))
        frame[3*i:3*i+3]=bytes(color)
    if mode=="column":
        for n in range(number+1,number+turn_count+1):
            i=start+(length-n if reverse else n-1)
            frame[3*i:3*i+3]=bytes((intensity,0,0))
        n=number+turn_count+1
        if preview_next and n<=length:
            i=start+(length-n if reverse else n-1)
            frame[3*i:3*i+3]=bytes((0,0,intensity))
    return frame
def make_grid_frame(total,pattern,level):
    if not isinstance(total,int) or not 1<=total<=8192 or not isinstance(pattern,str) or len(pattern)!=total:
        raise ValueError("Grid frame must match the controller's configured length.")
    if not 0<=level<=100: raise ValueError("Grid brightness must be 0–100%.")
    v=round(level*255/100)
    colors={"0":(0,0,0),"G":(0,v,0),"W":(v,v,v),"R":(v,0,0),"B":(0,0,v)}
    if any(c not in colors for c in pattern): raise ValueError("Invalid grid color.")
    return bytes(value for c in pattern for value in colors[c])
# Keep UDP bursts short and leave time for the receiver between datagrams.
PIXELS_PER_PACKET = 200
PACKET_GAP_SECONDS = 0.002

PANEL3_HOST = "quad2.local"
PANEL3_LENGTH = 388

def post_panel3(data):
    body=json.dumps({"tt":0,"udpn":{"nn":True},**data},separators=(",",":")).encode()
    req=urllib.request.Request("http://"+PANEL3_HOST+"/json/state",body,{"Content-Type":"application/json"})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(req,timeout=3) as response:
        if not json.load(response).get("success"):
            raise ValueError("WLED rejected the Panel 3 update.")

def pixel_ranges(rgb):
    # WLED individual pixel ranges have an exclusive end.
    ranges=[]
    start=0
    while start<PANEL3_LENGTH:
        color=rgb[start*3:start*3+3]
        end=start+1
        while end<PANEL3_LENGTH and rgb[end*3:end*3+3]==color:
            end+=1
        ranges.extend([start,end,color.hex()])
        start=end
    return ranges

class Panel3Test:
    # JSON pixels stay frozen until released. Expire abandoned browser sessions.
    def __init__(self):
        self.lock=threading.RLock()
        self.restore=None
        self.last=None
        self.deadline=0

    def stop(self):
        with self.lock:
            if self.restore is not None:
                post_panel3(self.restore)
                self.restore=self.last=None

    def watchdog(self):
        while True:
            time.sleep(1)
            with self.lock:
                if self.restore and time.monotonic()>self.deadline:
                    try:self.stop()
                    except Exception as err:print("Panel 3 restore failed:",err,flush=True)

    def begin(self):
        state=read_wled(PANEL3_HOST,"/json/state")
        segments=state["seg"]
        target=next((x for x in segments if x["id"]==0),{})
        if (target.get("start"),target.get("stop"))!=(0,PANEL3_LENGTH) or any(
                x["id"]!=0 and x["start"]<PANEL3_LENGTH for x in segments):
            raise ValueError("Check Panel 3 segment 0 (pixels 0–387).")
        if target.get("frz") or target.get("rev") or target.get("mi") or target.get("grp",1)!=1 or target.get("spc") or target.get("of"):
            raise ValueError("Panel 3 needs an unfrozen, forward 1:1 segment.")
        original={"id":0,"on":target["on"],"frz":False,"bri":target["bri"]}
        setup={"id":0,"on":True,"bri":255}
        self.restore={"on":state["on"],"seg":[original]}
        wake={"on":True,"seg":[setup]}
        if not state["on"]:
            # Global power must be on before WLED accepts individual pixels.
            original.update(fx=target["fx"],col=target["col"])
            setup.update(fx=0,col=[[0,0,0]])
            for x in segments:
                if x["id"] and x["on"]:
                    wake["seg"].append({"id":x["id"],"on":False})
                    self.restore["seg"].append({"id":x["id"],"on":True})
        post_panel3(wake)

    def show(self,frame):
        rgb=bytes(frame[:3*PANEL3_LENGTH])
        if len(rgb)!=3*PANEL3_LENGTH or any(frame[3*PANEL3_LENGTH:]):
            raise ValueError("Invalid Panel 3 range.")
        with self.lock:
            self.deadline=time.monotonic()+6
            if self.restore is None:self.begin()
            if self.last!=rgb:
                post_panel3({"seg":{"id":0,"i":pixel_ranges(rgb)}})
                self.last=rgb

panel3_test=Panel3Test()

def transmit(ip,d,frame):
    if ip==PANEL3_HOST and d.get("panel3Only") is True and d.get("panel3") is True:
        if int(d.get("start",0))!=0 or int(d.get("length",PANEL3_LENGTH))!=PANEL3_LENGTH:
            raise ValueError("Panel 3 requires output 1, length 388.")
        panel3_test.show(frame)
    else:
        if ip==PANEL3_HOST:panel3_test.stop()
        send_frame(ip,int(d["port"]),frame,d.get("panel3") is True)

def packets(frame,panel3=False):
    # WLED DNRGB protocol: type, timeout seconds, big-endian start index, RGB data.
    # Keep output 1 intact for Panel 3, then resume normal controller-wide updates.
    offset=0
    if panel3 and len(frame)>=3*PANEL3_LENGTH:
        yield bytes((4,2,0,0))+frame[:3*PANEL3_LENGTH]
        offset=PANEL3_LENGTH
    for offset in range(offset,len(frame)//3,PIXELS_PER_PACKET):
        yield b"\x04\x02"+struct.pack(">H",offset)+frame[offset*3:(offset+PIXELS_PER_PACKET)*3]
def send_frame(ip,port,frame,panel3=False,panel3_only=False):
    if not 1<=port<=65535: raise ValueError("Invalid UDP port.")
    # Clip only dedicated Panel 3 tests. Mixed grids still need the other outputs.
    if panel3_only and panel3 and ip==PANEL3_HOST:
        frame=frame[:3*PANEL3_LENGTH]
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        for index, packet in enumerate(packets(frame,panel3 and ip==PANEL3_HOST)):
            if index:
                time.sleep(PACKET_GAP_SECONDS)
            s.sendto(packet,(ip,port))

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Rockface Pixel Counter</title>
<style>
:root{color-scheme:dark;--bg:#101511;--card:#1a221d;--line:#37463c;--muted:#a9b8ac;--green:#a4f4ae;--red:#ff827b}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f3f7f3;font:16px system-ui,-apple-system,sans-serif}main{max-width:1060px;margin:auto;padding:24px 16px 50px}header{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:20px}h1{font-size:26px;margin:4px 0;letter-spacing:-.04em}h2{font-size:17px;margin:0 0 14px}small,.muted{color:var(--muted)}p{line-height:1.45;margin:8px 0}section{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:17px;margin:12px 0}label{font-size:13px;color:var(--muted);display:block;margin:8px 0}input,select,button{font:inherit;border:1px solid var(--line);border-radius:10px;padding:11px;color:inherit;background:#111913;min-width:0}input,select{width:100%}button{cursor:pointer;touch-action:manipulation;font-weight:650;min-height:44px}button:disabled{opacity:.35;cursor:default}button.primary{background:var(--green);color:#102716;border:0}button.stop{background:#482825;color:#fff;border-color:#75413e}.row{display:flex;gap:9px;align-items:end}.row>*{flex:1}.row>button{flex:0 0 auto}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.num{text-align:center;padding:20px 0}.num input{font-size:76px;font-weight:750;letter-spacing:-.07em;text-align:center;background:none;border:0;padding:0;max-width:310px;appearance:textfield}.num input::-webkit-inner-spin-button{appearance:none}.strip{display:flex;gap:4px;justify-content:center;padding:13px 0}.dot{width:11px;height:11px;border-radius:50%;background:#334238}.dot.green{background:#70e68a}.dot.red{background:#fff;box-shadow:0 0 10px #ffffff88}.status{font-size:13px;color:var(--green);overflow-wrap:anywhere}.status.error{color:var(--red)}.pill{border-radius:100px;border:1px solid var(--line);padding:6px 10px;font-size:12px;white-space:nowrap}.actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}.records{font-size:14px;overflow-wrap:anywhere}.records li{margin:8px 0}.danger{color:var(--red)}input[type=checkbox]{width:auto;accent-color:var(--green)}.check{display:flex;align-items:center;gap:8px}details summary{cursor:pointer;color:var(--muted)}@media(max-width:450px){main{padding:16px 10px}section{padding:13px}.num input{font-size:66px}h1{font-size:23px}.grid{gap:6px}}

.column-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.column-toolbar>*{flex:1}.column-toolbar button{min-width:130px}
.panel-guide{display:flex;gap:12px;flex-wrap:wrap;color:var(--muted);font-size:12px;margin:12px 0 8px}
.panel-guide span:before{content:"";display:inline-block;width:9px;height:9px;margin-right:5px;border-radius:50%;background:#779282}.panel-guide .done:before{background:var(--green)}.panel-guide .current:before{background:#fff}
.facade-scroller{position:relative;overflow-x:auto;overscroll-behavior-x:contain;padding:0 0 10px;scrollbar-color:#647969 #111913}
.facade{display:flex;align-items:flex-end;gap:5px;min-width:max-content;padding:12px 4px 2px}
.column{width:65px;display:flex;flex-direction:column;align-items:center;gap:5px;padding:4px;border-radius:9px;border:1px solid transparent;position:relative;flex-shrink:0}
.column.group-start{margin-left:8px;border-left:1px dashed #647969}
.column.active{background:#26382b;border-color:#8cec9d}
.column-header{padding:3px 2px;width:100%;min-height:42px;background:transparent;border:0;border-radius:6px;font-size:12px;line-height:1.3}
.column-header small{display:block;font-size:11px;font-weight:400}.column.confirmed .column-header{color:var(--green)}
.column-track{position:relative;width:41px;height:var(--h,180px);display:flex;justify-content:center;align-items:center;touch-action:pan-x}

.column-track:before{content:none}
.column-track input{-webkit-appearance:none;appearance:none}
.column-track input::-webkit-slider-runnable-track{height:5px;border-radius:5px;background:linear-gradient(to right,#83d99a 0%,#83d99a var(--progress,0%),#43534a var(--progress,0%),#43534a 100%)}
.column-track input::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:15px;height:15px;border-radius:50%;margin-top:-5px;background:#8ca297;border:2px solid #17201a}
.column-track input::-moz-range-track{height:5px;border-radius:5px;background:#43534a}
.column-track input::-moz-range-progress{height:5px;border-radius:5px;background:#83d99a}
.column-track input::-moz-range-thumb{width:13px;height:13px;border-radius:50%;background:#8ca297;border:2px solid #17201a}
.column.active input::-webkit-slider-thumb{background:#fff}
.column.active input::-moz-range-thumb{background:#fff}
.pixel-rail{position:absolute;top:7.5px;bottom:7.5px;right:0;width:13px;pointer-events:none}
.rail-pixel{position:absolute;right:4px;width:4px;height:4px;border-radius:50%;background:#536457;transform:translateY(-50%)}
.rail-pixel.included{background:#83d99a}
.rail-pixel.tip{background:#fff;width:7px;height:7px;right:2.5px}
.rail-pixel.hidden{background:#ff6868;border:1px solid #501d1d;border-radius:2px;width:8px;height:8px;right:2px;transform:translateY(-50%) rotate(45deg);z-index:2}
.rail-pixel.hidden.tip{outline:1px solid #fff}
.panel-guide .hidden-guide:before{background:#ff6868;border-radius:2px;transform:rotate(45deg)}

.hidden-summary{color:#ff9a9a;font-size:13px;overflow-wrap:anywhere}
.facade{gap:16px}
.turn-marker{position:absolute;right:-17px;z-index:3;min-height:24px;min-width:22px;padding:2px 4px;border:1px dashed #65766a;background:#1a221d;color:#a9b8ac;font-size:11px;border-radius:7px}
.turn-marker.top{top:45px}.turn-marker.bottom{bottom:82px}
.turn-marker.has-hidden{background:#412124;color:#ff9a9a;border-color:#ff6868}
.turn-marker.selected-turn{outline:1px solid #fff}
.junction-editor{border:1px solid #75413e;background:#302022;border-radius:12px;padding:12px;margin:12px 0}
.junction-editor h3{font-size:15px;margin:0 0 8px;color:#ff9a9a}
.junction-row{display:grid;grid-template-columns:1fr 44px 40px 44px;align-items:center;gap:6px}
.junction-row strong{text-align:center;font-size:21px;color:#ff9a9a}
.junction-row button{padding:6px}
.junction-editor .check{color:#c7d3cf;font-size:13px;margin:10px 0 0}
.junction-editor p{font-size:13px;margin:8px 0 0}


.column-track input{position:absolute;top:50%;left:50%;width:var(--h,180px);height:32px;transform:translate(-50%,-50%) rotate(90deg);accent-color:#83988a;padding:0;border:0;background:transparent;touch-action:none;cursor:ns-resize}
.column-track.up input{transform:translate(-50%,-50%) rotate(-90deg)}
.column.active input{accent-color:var(--red)}.column.confirmed:not(.active) input{accent-color:var(--green)}
.column-tail{font-size:11px;color:var(--muted);text-align:center;line-height:1.35;white-space:nowrap}.column-tail strong{display:block;font-size:13px;color:#f3f7f3}.column.confirmed .column-tail strong{color:var(--green)}
.column-stepper{display:grid;grid-template-columns:1fr 1fr;gap:3px;width:100%;margin-top:3px}
.column-stepper button{padding:2px 0;font-size:16px;min-height:36px;min-width:0;border-radius:6px;font-weight:700;background:#101913}
.column-stepper button:disabled{opacity:.35}
.column-summary{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:12px}.metric{padding:9px;background:#111913;border:1px solid var(--line);border-radius:9px;font-size:12px;color:var(--muted)}.metric strong{display:block;color:#fff;font-size:21px;font-variant-numeric:tabular-nums}
.column-actions{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:10px}.column-actions button{padding:9px 5px;font-size:14px}
@media(max-width:480px){.column{width:59px}.column-track{width:36px}.column-toolbar button{min-width:115px;font-size:14px}.column-actions{grid-template-columns:1fr 1fr}.column-actions .primary{grid-column:1/-1}}

.grid-options{display:flex;flex-wrap:wrap;gap:7px;margin:10px 0}.grid-panel-option{display:flex;align-items:center;gap:6px;border:1px solid #43574a;border-radius:9px;padding:7px 10px;font-size:13px;color:#f3f7f3;margin:0}
.grid-panel-option input{accent-color:#83d99a}.grid-panel-option:has(input:disabled){opacity:.45}
.grid-preview-scroll{overflow:auto;max-height:460px;border:1px solid #394a40;background:#111913;border-radius:11px;padding:12px;margin:12px 0}
.grid-panels-preview{display:flex;align-items:flex-end;gap:18px;min-width:max-content}
.grid-panel-preview{display:flex;flex-direction:column;gap:6px}.grid-panel-preview h3{font-size:12px;color:#a9b8ac;margin:0}
.grid-dot-matrix{display:grid;gap:3px;align-items:center;justify-items:center}
.grid-pixel{width:9px;height:9px;border-radius:50%;background:#39483e}.grid-pixel.G{background:#83d99a}.grid-pixel.W{background:#fff}.grid-pixel.R{background:#ff6868}.grid-pixel.B{background:#7d9dff}
.grid-pixel.empty{visibility:hidden}.grid-dot-matrix .grid-col-label{font-size:9px;color:#b2bfb5;text-align:center;line-height:12px}
.grid-test-actions{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:10px}

.facade{padding-left:30px;padding-right:30px}
.turn-marker.start-edge{left:-28px;right:auto}
.turn-marker.end-edge{right:-28px}
.turn-marker.start-edge::before{content:"● ";color:#70ef91}
.from-right .turn-marker{left:-17px;right:auto}
.from-right .turn-marker.start-edge{right:-28px;left:auto}
.from-right .turn-marker.end-edge{left:-28px}
.panel-offset-editor{border:1px solid #75413e;background:#302022;border-radius:12px;padding:12px;margin:12px 0}
.panel-offset-editor h3{font-size:15px;margin:0 0 10px}
.panel-offset-pair{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.panel-offset-card{border:1px solid #75413e;border-radius:10px;padding:9px;min-width:0}
.panel-offset-card label{margin:0 0 7px;color:#ffb4b4}
.panel-offset-card .offset-controls{display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;align-items:center;text-align:center}
.panel-offset-card strong{font-size:21px;color:#ff9a9a}
.panel-offset-card button{padding:4px;min-height:40px}
.panel-offset-card p{font-size:12px;margin:7px 0 0;overflow-wrap:anywhere}
.fold>summary{display:flex;align-items:center;justify-content:space-between;gap:12px;list-style:none;color:inherit;min-height:44px;margin:-9px 0}
.fold>summary::-webkit-details-marker{display:none}
.fold>summary h2{margin:0}
.fold>summary::after{content:"";width:8px;height:8px;border:solid var(--green);border-width:0 2px 2px 0;transform:rotate(45deg);margin:0 6px 4px;flex:none}
.fold[open]>summary::after{transform:rotate(225deg);margin:4px 6px 0}
.fold>summary:focus-visible{outline:2px solid var(--green);outline-offset:3px}
.fold>div,.folded-stop{margin-top:16px}
.folded-stop{width:100%}
.fold[open]+.folded-stop,.folded-stop[hidden]{display:none}
header{flex-wrap:wrap}
#toggleAll{font-size:13px;min-height:36px;padding:7px 10px}
#wireOrder{color:var(--green);font-size:14px;margin:10px 0 0}
.facade{direction:ltr;overflow-anchor:none}
</style></head><body><main>
<header><div><small>ROCKFACE XMAS LIGHTS</small><h1>Pixel Counter</h1></div><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:flex-end"><span class="pill" id="badge">Not connected</span><button id="toggleAll" aria-expanded="true">Collapse all</button><button id="restartApp" __RESTART_DISABLED__ title="Reload the Python script from disk on the host Mac" style="font-size:13px;min-height:36px;padding:7px 10px">Restart app</button></div></header><p class="status" id="restartStatus" role="status" hidden></p>
<section id="controllerView"><details class="fold" open><summary><h2>Controller</h2></summary><div id="controllerViewBody"><div class="row"><div><label for="host">IP address or .local hostname</label><input id="host" value="quad1.local" autocomplete="off"></div><button id="connect" class="primary">Connect</button></div><p class="status" id="connection">Connect to read WLED information. No lights change yet.</p><div class="row"><div><label for="panel">Panel</label><select id="panel"><option value="1">Panel 1 · 14 columns</option><option value="2">Panel 2 · 23 columns</option><option value="3">Panel 3 · 13 columns</option><option value="4">Panel 4 · 10 columns</option><option value="5">Panel 5 · 10 columns</option></select></div><div><label for="offset">Output start / offset (0-based)</label><input id="offset" type="number" min="0" value="0"></div></div><div class="row"><div><label for="length">Configured output length</label><input id="length" type="number" min="1" value="450"></div><div><label for="direction">Physical addressing</label><select id="direction"><option value="reverse">Reversed</option><option value="forward">Forward</option></select></div></div><label for="orientation">Panel wiring start (viewed from the front)</label>
<select id="orientation"><option value="top-left">Top left</option><option value="top-right">Top right</option><option value="bottom-left">Bottom left</option><option value="bottom-right">Bottom right</option></select>
<p class="muted" id="estimate">Panel 1 projected: 421 physical pixels. Verify direction using pixel 1 before counting.</p></div></details></section>
<section id="assignmentView"><details class="fold" open><summary><h2>Dig-Quad output assignments</h2></summary><div id="assignmentViewBody"><p class="muted">Controller 1: Panels 1–2 → outputs 1–2. Controller 2: Panels 3–5 → outputs 1–3. Reads WLED's configured output order; no controller configuration is changed.</p>
<div class="row"><div><label for="quad1">Dig-Quad 1 IP / hostname</label><input id="quad1" value="quad1.local"></div><div><label for="quad2">Dig-Quad 2 IP / hostname</label><input id="quad2" placeholder="e.g. quad2.local"></div></div>
<button id="assignOutputs" style="margin-top:10px;width:100%">Read and assign WLED outputs</button><p class="status" id="assignmentStatus"></p><div id="assignmentSummary" class="records"></div></div></details></section><section id="columnView"><details class="fold" open><summary><h2>Count by column</h2></summary><div id="columnViewBody">
<p class="muted">Adjust a column with its slider or the − / + buttons. Established pixels are green, the active pixel is white, and hidden pixels are red. Move to the last visible pixel in the column. Set the hidden count at its outgoing turn separately, then confirm the column. Red turn badges show the intervening hidden pixels.</p><div class="actions" style="margin-top:12px"><button class="primary" id="start" disabled>Start test</button><button class="stop" id="stop" disabled>Stop & resume WLED</button></div><p class="status" id="testStatus">No realtime frames sent.</p>
<div class="panel-guide"><span>Not added</span><span class="done">Established</span><span class="current">Active pixel</span><span class="hidden-guide">Hidden pixel</span></div>
<p id="wireOrder" role="status"></p><div class="facade-scroller" id="facadeScroller" tabindex="0" aria-label="Scrollable panel columns"><div class="facade" id="facade"></div></div>
<div class="column-summary"><div class="metric">Column<strong id="selectedColumn">1</strong></div><div class="metric">Column run count<strong id="localPixel">1</strong></div><div class="metric">Total physical pixel<strong id="globalPixel">1</strong></div></div>
<p class="status" id="columnStatus"></p><p class="hidden-summary" id="hiddenSummary"></p>
<div class="panel-offset-editor" id="panelOffsets"><h3>Panel start &amp; end offsets</h3>
<div class="panel-offset-pair"><div class="panel-offset-card"><label id="leadingLabel">Start · top of C1</label><div class="offset-controls"><button id="leadingMinus" aria-label="Remove a hidden start pixel">−</button><strong id="leadingCount">0</strong><button id="leadingPlus" aria-label="Add a hidden start pixel">+</button></div><p id="leadingStatus" class="muted"></p></div>
<div class="panel-offset-card"><label id="trailingLabel">End offset</label><div class="offset-controls"><button id="trailingMinus" aria-label="Remove a hidden end pixel">−</button><strong id="trailingCount">0</strong><button id="trailingPlus" aria-label="Add a hidden end pixel">+</button></div><p id="trailingStatus" class="muted"></p></div></div><p class="muted" id="offsetHelp">Offsets count hidden physical LEDs outside the first and last visible runs.</p></div>
<div class="junction-editor" id="junctionEditor"><h3 id="turnLabel">Bottom turn · C1 → C2</h3><div class="junction-row"><span>Hidden pixels in turn</span><button id="turnMinus" aria-label="Remove one hidden turn pixel">−</button><strong id="turnCount">0</strong><button id="turnPlus" aria-label="Add one hidden turn pixel">+</button></div><p class="muted" id="turnStatus"></p><label class="check"><input type="checkbox" id="previewNext">Preview next column's first pixel in blue</label></div>
<div class="column-actions"><button id="colMinus">−1 pixel</button><button id="colPlus">+1 pixel</button><button id="confirmColumn" class="primary" disabled>Confirm column + turn</button></div>
<div class="column-actions"><button id="colUndo">Undo last end</button><button id="colNext">Next unconfirmed</button><button id="colHidden">Mark hidden</button></div>
<p class="muted" id="columnProgress"></p>
</div></details><button class="stop folded-stop" id="pixelFoldStop" hidden>Stop pixel test</button></section>
<section id="gridView"><details class="fold" open><summary><h2>Grid verification</h2></summary><div id="gridViewBody">
<p class="muted">Choose a panel and test its current mapping. Confirmed columns use measured addresses; unconfirmed columns are clearly marked as estimates. Rows align from the bottom of each panel.</p>
<div class="grid-options" id="gridPanels"></div><button id="gridCurrent" style="width:100%">Use current panel</button><p class="status" id="gridReady"></p><p class="muted" id="gridDetails" style="white-space:pre-line"></p>
<div class="row"><div><label for="gridPattern">Pattern</label><select id="gridPattern"><option value="all">All visible pixels</option><option value="column" selected>Vertical column sweep</option><option value="row">Horizontal row sweep</option><option value="checker">Checkerboard</option><option value="diagonal">Diagonal sweep</option></select></div><div><label for="gridLevel">Grid brightness <span id="gridPct">5</span>%</label><input id="gridLevel" type="range" min="0" max="100" step="1" value="5"></div></div>
<label class="check"><input type="checkbox" id="gridHidden">Illuminate hidden pixels red</label>
<div class="grid-preview-scroll"><div class="grid-panels-preview" id="gridPreview"></div></div>
<div class="row"><button id="gridPrev">−</button><div><label for="gridStep" id="gridStepLabel">Position</label><input id="gridStep" type="number" min="1" value="1"></div><button id="gridNext">+</button><button id="gridSweep">Auto sweep</button></div>
<div class="grid-test-actions"><button class="primary" id="gridStart" disabled>Start grid test</button><button class="stop" id="gridStop" disabled>Stop grid test</button></div>
<p class="status" id="gridStatus">No grid frames sent.</p></div></details><button class="stop folded-stop" id="gridFoldStop" hidden>Stop grid test</button></section>
<section id="directView"><details class="fold" open><summary><h2>Test pixel / direct address</h2></summary><div id="directViewBody"><div class="num"><small>PHYSICAL PIXEL NUMBER</small><br><input aria-label="Physical pixel number" id="number" type="number" value="1" min="1" max="450"><p class="muted" id="index">WLED index —</p><div class="strip" id="dots"></div></div><div class="grid"><button data-step="-100">−100</button><button data-step="-10">−10</button><button data-step="-1">−1</button><button data-step="100">+100</button><button data-step="10">+10</button><button data-step="1">+1</button></div><div class="row"><div><label for="mode">Illumination</label><select id="mode"><option value="column" selected>Fill current column</option><option value="single">Single white pixel</option><option value="cumulative">Green prefix + white marker</option></select></div><div><label for="level">Pixel brightness <span id="pct">5</span>%</label><input id="level" type="range" min="0" max="100" step="1" value="5"></div></div><div class="row"><div><label for="speed">Auto step interval</label><select id="speed"><option value="1000">1 sec</option><option value="2000" selected>2 sec</option><option value="4000">4 sec</option></select></div><button id="scan" disabled>Start auto scan</button></div></div></details></section>
<section id="recordsView"><details class="fold" open><summary><h2>Record physical observations</h2></summary><div id="recordsViewBody"><p class="muted">Select the last responding pixel or mark individual hidden pixels (such as a leading spare). Junction counts are recorded separately; all hidden LEDs still count electrically.</p><div class="actions"><button id="last" class="primary">Confirm last pixel</button><button id="hidden">Toggle hidden pixel</button><button id="boundary">Record column end</button><button id="undo">Undo column end</button></div><div class="records" id="records"></div><div class="actions"><button id="export">Export measurements JSON</button><button id="import">Import measurements JSON</button><input type="file" id="importFile" accept=".json,application/json" hidden style="display:none"><button id="backup" disabled>Download WLED state</button></div></div></details></section><details><summary>Testing notes</summary><p>Run on your private home network. No persistent WLED configuration is written. Realtime UDP frames temporarily replace all outputs on the selected controller; after the last frame WLED normally resumes its prior state in approximately two seconds. Do not run with another realtime sender. If no light responds, check WLED Sync settings for UDP realtime reception, realtime LED offset, main-segment-only settings, and brightness. Set offset to 0 in WLED if needed. If reversed pixel 1 does not reach the first physical LED, use Forward; verify pixel 1 and 2 visually. A dark pixel is not proof of the end of the chain: check power and data continuity and hidden LEDs. If all configured pixels respond, increase output length manually in WLED, then reconnect. The exported measurements are not yet a final 2D Cartesian ledmap.</p></details>
</main><script>
const $=id=>document.getElementById(id), token="__TOKEN__", bootId="__BOOT_ID__", api=async(path,body)=>{let r=await fetch('/'+token+'/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});let j=await r.json();if(!r.ok)throw Error(j.error||'Request failed');return j};
let info=null, active=false, auto=false, sending=false, epoch=0, timer=null, scanAt=0, records={}, selectedCol=0, layoutKey="", columnNodes=[],gridTesting=false,gridBusy=false,gridAuto=false,gridNextAt=0,gridSessions=[],gridSelected=new Set([1]),gridPanelNodes=[],gridPreviewKey="";
try{records=JSON.parse(localStorage.getItem('rockface-counter-v1')||'{}')}catch{}
function save(){try{localStorage.setItem('rockface-counter-v1',JSON.stringify(records))}catch{}}
let positions={};
function saveView(){
 let pixel=val('number');
 if(Number.isInteger(pixel)&&pixel>=1&&pixel<=val('length'))positions[val('panel')]={column:selectedCol,pixel,length:val('length'),host:$('host').value,offset:val('offset')};
 try{localStorage.setItem('rockface-counter-view-v1',JSON.stringify({positions,panel:$('panel').value,host:$('host').value,offset:val('offset'),length:val('length'),direction:$('direction').value,level:val('level'),mode:$('mode').value,gridSelected:[...gridSelected],gridPattern:$('gridPattern').value,gridLevel:val('gridLevel'),gridHidden:$('gridHidden').checked,quad1:$('quad1').value,quad2:$('quad2').value}))}catch{}}

function status(id,t,error=false){$(id).textContent=t;$(id).classList.toggle('error',error)}
function val(id){return Number($(id).value)}
function settings(){let c=columnLayout()[selectedCol],n=val('number'),atEnd=c&&(!c.confirmed||n===c.end),turn=atEnd?c.turn:0,r=getRecord(),limit=val('length');return {panel3:r.panel===3&&val('offset')===0&&limit===388,establishedEnd:Math.min((c?.start||1)-1,Math.max(leadingCount(r),r.columnEnds.at(-1)||0)),hiddenPixels:exportRecord(r).hidden.filter(h=>Number.isInteger(h)&&h>=1&&h<=limit),columnStart:c?.start||1,turnCount:turn,previewNext:Boolean(atEnd&&c.hasTurn&&$('previewNext').checked&&n+turn<val('length')),host:$('host').value, total:info?.leds?.count||0, port:info?.udpport||21324,start:val('offset'),length:val('length'),number:val('number'), reverse:$('direction').value==='reverse',mode:$('mode').value,level:val('level')}}
function update(){let n=val('number'),l=val('length'),o=val('offset');$('number').max=l;$('pct').textContent=$('level').value; $('index').textContent=(Number.isInteger(n)&&n>=1&&n<=l)?'WLED index '+(o+($('direction').value==='reverse'?l-n:n-1)):'Enter a pixel in the output range';$('dots').replaceChildren(...Array.from({length:21},(_,i)=>{let e=document.createElement('span');e.className='dot '+(i===10?'red':i<10&&['cumulative','column'].includes($('mode').value)?'green':'');return e}));$('start').disabled=!info||active;$('stop').disabled=!active;$('scan').disabled=!active;$('scan').textContent=auto?'Pause auto scan':'Start auto scan';for(let id of ['host','connect','panel','offset','length','direction','orientation'])$(id).disabled=active;$('backup').disabled=!info;renderRecords();renderColumns();updateGrid();renderAssignments();saveView()}
function setNumber(n,keepColumn=false){$('number').value=Math.max(1,Math.min(val('length')||1,n));if(!keepColumn)selectColumnForNumber();update()}
function getRecord(){let k=$('panel').value;if(!records[k])records[k]={panel:Number(k),hidden:[],columnEnds:[],lastPhysicalPixel:null};return records[k]}
function capture(){let r=getRecord(),s=settings();r.controller=info?.name||$('host').value;r.host=s.host;r.outputStart=s.start;r.configuredOutputLength=s.length;r.reversed=s.reverse;return r}
// Estimates are navigation guides, never measurements. Panel 1 comes from the
// earlier 421-pixel projection; the other panels use approximate pitch counts.
const groupSizes={1:[5,7,2],2:[2,16,5],3:[5,6,2],4:[2,6,2],5:[2,6,2]};
const faceHeights={2:[154.75,132,132],3:[110,117,117],4:[150.5,138,158],5:[116,109.5,109.5]};
// Wire indices stay fixed. Only the physical view and grid coordinates change.
const starts=['top-left','top-right','bottom-left','bottom-right'];
const defaults={1:'top-left',2:'bottom-right',3:'bottom-right',4:'top-right',5:'top-right'};
function corner(r){return starts.includes(r.orientation)?r.orientation:defaults[r.panel]}
function rightStart(r){return corner(r).endsWith('right')}
const panel2Total=851;
// Physical labels count from the left. Keep stored measurements in wire order.
function columnNumber(r,i){
 if(!rightStart(r))return i+1;
 return groupSizes[r.panel].reduce((sum,width)=>sum+width,0)-i;
}
function descends(r,i){return corner(r).startsWith('top')===(i%2===0)}
function restorePosition(){
 let r=getRecord(), pos=positions[r.panel];
 if(!r.host && pos?.host===$('host').value && pos.offset===val('offset') && !info && Number.isInteger(pos.length) && pos.length>0 && pos.length<=8192)$('length').value=pos.length;
 let a=columnLayout();
 $('orientation').value=corner(r);
 if(pos && a[pos.column] && Number.isInteger(pos.pixel) && pos.pixel>=1 && pos.pixel<=val('length')){
  selectedCol=pos.column;
  // An estimated boundary may have moved since the position was saved.
  const c=a[pos.column];
  setNumber(pos.pixel,pos.pixel>=c.start && (!c.confirmed || pos.pixel<=c.physicalEnd));
 }else{
  let c=a.find(x=>!x.confirmed && r.draftCounts?.[x.i+1]) || a[r.columnEnds.length-1];
  if(c && c.max>0)chooseColumn(c.i);
  else setNumber(leadingCount(r)+1);
 }
 let box=columnNodes[selectedCol]?.box;
 let scroller=$('facadeScroller');
 if(box)scroller.scrollLeft=box.offsetLeft+(box.offsetWidth-scroller.clientWidth)/2;
}
$('orientation').onchange=()=>{
 const scroller=$('facadeScroller'),r=getRecord(),wasRight=rightStart(r);
 const left=scroller.scrollLeft,oldMax=scroller.scrollWidth-scroller.clientWidth;
 r.orientation=$('orientation').value;save();
 let c=columnLayout()[selectedCol];
 if(!c.confirmed && !r.draftCounts?.[selectedCol+1] && c.max>0)chooseColumn(selectedCol);
 else update();
 // Mirror the viewport as well as the columns, without scrolling the page.
 const max=scroller.scrollWidth-scroller.clientWidth;
 if(max>0)scroller.scrollLeft=wasRight===rightStart(r)?left:
   (oldMax>0?max*(1-left/oldMax):(rightStart(r)?max:0));
};
function estimates(panel){
 let values=physicalEstimates(panel);
 const r=records[panel]||{panel};
 if(rightStart(r))values.reverse();
 if(panel!==2)return values;
 // Fit only unmeasured spans to the known wire length. Leave saved runs intact.
 let remaining=(r.lastPhysicalPixel??panel2Total)-(r.columnEnds?.at(-1)??leadingCount(r));
 const free=[];
 for(let i=r.columnEnds?.length||0;i<values.length;i++){
  const turn=outgoingCount(r,i,values.length),draft=r.draftCounts?.[i+1];
  remaining-=turn+(draft||1);
  if(!draft)free.push(i);
 }
 const weight=free.reduce((sum,i)=>sum+values[i],0);
 let cumulative=0,allocated=0;
 for(const i of free){
  cumulative+=values[i];
  const target=Math.round(Math.max(0,remaining)*cumulative/weight);
  values[i]=1+target-allocated+outgoingCount(r,i,values.length);
  allocated=target;
 }
 return values;
}
function physicalEstimates(panel){
 if(panel===1){let ends=[30,59,88,117,146,176,205,235,265,296,327,360,391,421];return ends.map((e,i)=>e-(ends[i-1]||0))}
 let [l,f,r]=groupSizes[panel],[a,b,c]=faceHeights[panel],heights=[...Array(l).fill(a),...Array.from({length:f},(_,i)=>a+(b-a)*i/Math.max(1,f-1)),...Array(r).fill(c)];
 return heights.map(h=>Math.max(1,Math.round(h*25.4/100)));
}
function leadingCount(r){return Math.max(0,Math.floor(Number(r.leadingHidden)||0))}
function trailingCount(r){return Math.max(0,Math.floor(Number(r.trailingHidden)||0))}
function outgoingCount(r,i,count){return i===count-1?trailingCount(r):Math.max(0,Math.floor(Number(r.junctionHidden?.[i+1])||0))}
function columnLayout(){
 let p=Number($('panel').value), est=estimates(p), rec=getRecord(), ends=rec.columnEnds, prev=leadingCount(rec), limit=Math.max(0,Math.floor(val('length')));
 return est.map((e,i)=>{
  let start=prev+1, confirmed=i<ends.length, hasTurn=i<est.length-1, turn=outgoingCount(rec,i,est.length);
  let draft=Number(rec.draftCounts?.[i+1]), provisional=Number.isInteger(draft)&&draft>=1?draft+turn:Math.max(e,turn+1);
  let physicalEnd=confirmed?ends[i]:prev+provisional,end=physicalEnd-turn;
  let length=Math.max(1,end-prev), available=Math.max(0,limit-start+1-turn);
  let max=confirmed?Math.min(length,available):Math.min(available,Math.max(e+15,length));
  // A direct-address test may land beyond the guide's normal search band.
  if(!confirmed){
   let hints=rec.hidden.filter(h=>rec.hiddenColumnHints?.[h]===i+1&&h>=start);
   if(hints.length)max=Math.min(available,Math.max(max,Math.max(...hints)-start+1));
   if(i===selectedCol&&val('number')>=start)max=Math.min(available,Math.max(max,val('number')-start+1));
  }
  prev=physicalEnd;return {i,start,end,physicalEnd,length,max,confirmed,estimate:e,down:descends(rec,i),turn,hasTurn};
 })
}
function selectColumnForNumber(){
 let a=columnLayout(),n=val('number');
 let hit=a.findIndex(c=>n>=c.start&&n<=c.physicalEnd);
 selectedCol=hit>=0?hit:n>a.at(-1).end?a.length-1:0;
}
function chooseColumn(i,n=null,scroll=false){
 let a=columnLayout(),c=a[i];if(!c||c.max<1)return;
 selectedCol=i;let target=n===null?Math.min(c.end,val('length')):n;
 setNumber(Math.max(c.start,Math.min(c.start+c.max-1,target)),true);
 if(scroll)columnNodes[i]?.box.scrollIntoView({block:'nearest',inline:'nearest',behavior:'smooth'});
}
function stepColumn(i,delta){
 let a=columnLayout(),c=a[i],r=getRecord();if(!c)return;
 let current=i===selectedCol&&!c.confirmed?Math.max(1,val('number')-c.start+1):c.length;
 let target=Math.max(1,Math.min(val('length')-c.start+1-c.turn,current+delta));
 if(target===current||target<1)return;
 if(c.confirmed){
  if(!confirm('Changing confirmed column '+columnNumber(r,i)+' will reopen it and later confirmed columns for verification. Existing counts are retained as drafts. Continue?'))return;
  r.draftCounts??={};for(let x of a.slice(i))if(x.confirmed)r.draftCounts[x.i+1]=x.length;
  r.columnEnds.splice(i);
  status('testStatus','Column '+columnNumber(r,i)+' and following confirmed runs reopened. Verify their new addresses.');
 }
 r.draftCounts??={};r.draftCounts[i+1]=target;save();
 selectedCol=i;$('mode').value='column';setNumber(columnLayout()[i].start+target-1,true);
}
function hiddenForColumn(c,a,r,n){
 return r.hidden.filter(h=>{
  if(h<c.start||h>c.start+c.max-1)return false;
  let confirmed=a.find(x=>x.confirmed&&h>=x.start&&h<=x.end);
  if(confirmed)return confirmed.i===c.i;
  if(c.confirmed)return false;
  let hint=r.hiddenColumnHints?.[h], hinted=a[hint-1];
  if(hinted&&!hinted.confirmed&&h>=hinted.start&&h<hinted.start+hinted.max)return hinted.i===c.i;
  return h<=(c.i===selectedCol?Math.max(c.end,n):c.end);
 });
}
function renderColumns(){
 let a=columnLayout(),r=getRecord(),p=Number($('panel').value),groups=groupSizes[p],n=val('number');
 selectedCol=Math.max(0,Math.min(a.length-1,selectedCol));
 let key=corner(r)+':'+p+':'+a.map(c=>[c.start,c.end,c.confirmed].join('/')).join(',');
 if(key!==layoutKey){
  layoutKey=key;columnNodes=[];let root=$('facade');root.replaceChildren();
  const rtl=rightStart(r);
  root.classList.toggle('from-right',rtl);
  $('wireOrder').textContent='C'+columnNumber(r,0)+' starts at the '+corner(r).replace('-',' ')+(rtl?' · ← Right to left':' · Left to right →');
  let maxEst=Math.max(...a.map(c=>c.estimate));
  a.forEach(c=>{
   let box=document.createElement('div');box.className='column';
   let x=rightStart(r)?a.length-1-c.i:c.i;
   if(x===groups[0]||x===groups[0]+groups[1])box.classList.add('group-start');
   let head=document.createElement('button');head.className='column-header';head.type='button';
   let name=document.createElement('span');name.textContent='C'+columnNumber(r,c.i)+' '+(c.down?'↓':'↑');
   let group=document.createElement('small');group.textContent=x<groups[0]?'Left':x<groups[0]+groups[1]?'Face':'Right';
   head.append(name,group);head.onclick=()=>{$('mode').value='column';chooseColumn(c.i)};box.append(head);
   let track=document.createElement('div');track.className='column-track'+(c.down?'':' up');track.style.setProperty('--h',Math.round(100+125*c.estimate/maxEst)+'px');
   let slider=document.createElement('input');slider.type='range';slider.min='1';slider.step='1';slider.setAttribute('aria-label','Column '+columnNumber(r,c.i)+' physical pixel along wire');
   slider.oninput=()=>{$('mode').value='column';let live=columnLayout()[c.i];chooseColumn(c.i,live.start+Number(slider.value)-1)};
   slider.onchange=()=>{let x=columnLayout()[c.i];if(!x.confirmed&&selectedCol===c.i){let r=getRecord();r.draftCounts??={};r.draftCounts[c.i+1]=Math.max(1,val('number')-x.start+1);save();chooseColumn(c.i)}};
   slider.onpointerdown=()=>{if(auto){auto=false;update()}};let rail=document.createElement('div');rail.className='pixel-rail';rail.setAttribute('aria-hidden','true');track.append(slider,rail);box.append(track);
   let tail=document.createElement('div');tail.className='column-tail';let count=document.createElement('strong'),span=document.createElement('span');tail.append(count,span);box.append(tail);
   let stepper=document.createElement('div');stepper.className='column-stepper';
   let minus=document.createElement('button'),plus=document.createElement('button');minus.type=plus.type='button';minus.textContent='−';plus.textContent='+';
   minus.setAttribute('aria-label','Decrease column '+columnNumber(r,c.i)+' pixel count');plus.setAttribute('aria-label','Increase column '+columnNumber(r,c.i)+' pixel count');
   minus.onclick=()=>stepColumn(c.i,-1);plus.onclick=()=>stepColumn(c.i,1);stepper.append(minus,plus);box.append(stepper);
   let turnBadge=null;if(c.hasTurn){turnBadge=document.createElement('button');turnBadge.type='button';turnBadge.className='turn-marker '+(c.down?'bottom':'top');turnBadge.onclick=()=>{if(selectedCol!==c.i)chooseColumn(c.i);$('junctionEditor').scrollIntoView({block:'nearest',behavior:'smooth'})};box.append(turnBadge)}
   let edgeBadge=null;if(c.i===0||c.i===a.length-1){
    edgeBadge=document.createElement('button');edgeBadge.type='button';edgeBadge.className='turn-marker '+(c.i===0?'start-edge '+(c.down?'top':'bottom'):'end-edge '+(c.down?'bottom':'top'));
    edgeBadge.onclick=()=>{if(selectedCol!==c.i)chooseColumn(c.i);$('panelOffsets').scrollIntoView({block:'nearest',behavior:'smooth'})};box.append(edgeBadge)
   }
   columnNodes.push({box,head,slider,rail,count,span,minus,plus,turnBadge,edgeBadge,railKey:''});
  });
  // Keep electrical indices stable and render the front view in physical order.
  const boxes=columnNodes.map(node=>node.box);
  root.replaceChildren(...(rtl?boxes.reverse():boxes));
 }
 a.forEach((c,i)=>{
  let el=columnNodes[i],selected=i===selectedCol;
  el.box.classList.toggle('active',selected);el.box.classList.toggle('confirmed',c.confirmed);
  el.slider.max=Math.max(1,c.max);el.slider.disabled=c.max<1;
  el.head.disabled=c.max<1;el.slider.value=selected?Math.max(1,Math.min(c.max,n-c.start+1)):Math.max(1,Math.min(c.max,c.length));
  let preview=selected?Math.max(0,Math.min(c.max,n-c.start+1)):Math.min(c.max,c.length);
  el.slider.style.setProperty('--progress',(c.max>1?100*(preview-1)/(c.max-1):0)+'%');
  el.count.textContent=selected?String(preview):(c.confirmed?'':'~')+c.length;
  el.span.textContent=c.start+'–'+(selected?c.start+preview-1:c.end);
  let stepCount=selected&&!c.confirmed?preview:c.length;
  el.minus.disabled=stepCount<=1||c.max<1;el.plus.disabled=c.start+stepCount+c.turn>val('length')||c.max<1;
  if(el.turnBadge){el.turnBadge.textContent=c.turn;el.turnBadge.classList.toggle('has-hidden',c.turn>0);el.turnBadge.classList.toggle('selected-turn',selected);el.turnBadge.title=(c.down?'Bottom':'Top')+' turn to C'+columnNumber(r,i+1)+': '+c.turn+' hidden pixels';el.turnBadge.setAttribute('aria-label',el.turnBadge.title)}
  if(el.edgeBadge){let isStart=i===0,count=isStart?leadingCount(r):trailingCount(r);el.edgeBadge.textContent=(isStart?'S':'E')+' '+count;el.edgeBadge.classList.toggle('has-hidden',count>0);el.edgeBadge.title=(isStart?'Panel start ('+(c.down?'top':'bottom')+')':'Panel end ('+(c.down?'bottom':'top')+')')+': '+count+' hidden pixels';el.edgeBadge.setAttribute('aria-label',el.edgeBadge.title)}
  // Marker positions use the actual slider range and wire direction, not roof pitch.
  // Hidden entries are physical numbers recorded by the user, never inferred.
  let hidden=hiddenForColumn(c,a,r,n);
  let key=c.max+':'+preview+':'+selected+':'+c.confirmed+':'+hidden.join(',');
  if(el.railKey!==key){
   el.railKey=key;let hiddenSet=new Set(hidden), positions=c.max<=120?Array.from({length:c.max},(_,j)=>j+1):[...new Set([...hidden.map(h=>h-c.start+1),preview])].filter(j=>j>0);
   el.rail.replaceChildren(...positions.map(j=>{
    let dot=document.createElement('span'),global=c.start+j-1,isHidden=hiddenSet.has(global);
    dot.className='rail-pixel'+(j<=preview&&(selected||c.confirmed)?' included':'')+(selected&&j===preview?' tip':'')+(isHidden?' hidden':'');
    let position=c.max>1?100*(j-1)/(c.max-1):0;
    dot.style.top=(c.down?position:100-position)+'%';dot.title='Pixel '+global+(isHidden?' (hidden)':'');return dot
   }));
  }
 });
 let c=a[selectedCol], local=n-c.start+1, next=r.columnEnds.length;
 let hiddenNow=r.hidden.filter(h=>h>=c.start&&h<=n);
 let hiddenRange=hiddenForColumn(c,a,r,n);
 $('hiddenSummary').textContent=(Math.max(0,local-hiddenNow.length))+' visible (not marked hidden) · '+hiddenNow.length+' hidden in selected count'+(hiddenRange.length?' · Hidden positions in run: '+hiddenRange.map(h=>(h-c.start+1)+' (#'+h+')').join(', '):'');
 $('selectedColumn').textContent=columnNumber(r,selectedCol)+' / '+a.length;
 $('localPixel').textContent=local>=1?local:'—';$('globalPixel').textContent=n||'—';
 $('columnStatus').textContent=c.max<1?'This run exceeds the configured output length. Increase it in WLED, then reconnect.':c.confirmed?'Confirmed run: '+c.start+'–'+c.end+' ('+c.length+' pixels).':selectedCol===next?'Next run starts at pixel '+c.start+'. Adjust the white marker to the last visible pixel before the turn.':'Estimated start '+c.start+'; confirm earlier runs first.';
 $('confirmColumn').disabled=!valid()||!active||selectedCol!==next||n<c.start||c.max<1||n+c.turn>val('length');
 renderPanelOffsets(r,a);
 $('junctionEditor').hidden=!c.hasTurn;
 $('turnLabel').textContent=(c.down?'Bottom':'Top')+' turn · C'+columnNumber(r,selectedCol)+' → C'+columnNumber(r,selectedCol+1);
 $('turnCount').textContent=c.turn;
 let turnEnd=c.confirmed?c.end:n,editable=c.hasTurn&&!c.confirmed&&valid()&&active;
 $('turnMinus').disabled=!editable||c.turn===0;
 $('turnPlus').disabled=!editable||turnEnd+c.turn>=val('length')-1;
 $('previewNext').disabled=!c.hasTurn||turnEnd+c.turn>=val('length')||(c.confirmed&&n!==c.end);
 $('turnStatus').textContent=(c.turn?'Hidden #'+(turnEnd+1)+'–'+(turnEnd+c.turn)+' · ':'')+'Next column starts at #'+(turnEnd+c.turn+1)+(c.confirmed?' · Undo this confirmation to revise the junction.':!active?' · Start test to edit.':selectedCol!==next?' · Draft junction; the final addresses will update after earlier columns are confirmed.':'');

 $('colNext').disabled=next>=a.length;$('colUndo').disabled=next===0;
 $('colHidden').disabled=!valid()||!active;$('colMinus').disabled=(c.confirmed?c.length:n-c.start+1)<=1;$('colPlus').disabled=(c.confirmed?c.end:n)>=val('length')-c.turn;
 $('colHidden').textContent=r.hidden.includes(n)?'Unmark hidden':'Mark hidden';
 if(p===2){
  const end=a.at(-1).physicalEnd;
  $('estimate').textContent='Panel 2 · '+panel2Total+' physical pixels including hidden LEDs. Columns numbered from the left.'+
   (val('length')<panel2Total?' Output length is too short for this panel.':'')+
   (end!==panel2Total?' Current runs total '+end+' pixels. Check counts and offsets.':'');
 }
 $('columnProgress').textContent=next+' of '+a.length+' columns confirmed · '+(r.columnEnds.at(-1)||0)+(p===2?' of '+panel2Total:'')+' physical pixels recorded through confirmed runs'+(next===a.length?' · Verify and confirm the actual last pixel below.':'');
}
function confirmColumn(){
 let r=getRecord(),n=val('number'),a=columnLayout(),i=r.columnEnds.length,c=a[i];
 if(!active||!valid()||selectedCol!==i||!c||n<c.start||n+c.turn>val('length'))return;
 r=capture();r.columnEnds.push(n+c.turn);if(mappedPanel(r)&&!selectedMaps().length){gridSelected.clear();gridSelected.add(r.panel)}if(r.draftCounts)delete r.draftCounts[i+1];save();auto=false;
 if(i+1<a.length)chooseColumn(i+1,null,true);else update();
 status('testStatus','Column '+columnNumber(r,i)+' confirmed through visible pixel '+n+(c.turn?' + '+c.turn+(c.hasTurn?' hidden turn pixels':' hidden end pixels'):'')+'; next address '+(n+c.turn+1));
}
function undoColumn(){let r=getRecord();if(!r.columnEnds.length)return;let i=r.columnEnds.length,count=groupSizes[r.panel].reduce((a,b)=>a+b,0),n=r.columnEnds.pop()-outgoingCount(r,i-1,count),start=(r.columnEnds.at(-1)||leadingCount(r))+1;r.draftCounts??={};r.draftCounts[i]=n-start+1;save();selectedCol=r.columnEnds.length;setNumber(n,true)}
function renderPanelOffsets(r,a){
 let first=a[0],last=a.at(-1),lead=leadingCount(r),tail=trailingCount(r),limit=val('length');
 $('leadingCount').textContent=lead;$('trailingCount').textContent=tail;
 $('leadingLabel').textContent='Start · '+(a[0].down?'top':'bottom')+' of C'+columnNumber(r,0);
 $('trailingLabel').textContent='End · '+(last.down?'bottom':'top')+' of C'+columnNumber(r,last.i);
 $('leadingStatus').textContent=lead?'Hidden #1–'+lead+' · first run starts #'+(lead+1):'First run starts #1';
 let end=last.confirmed?last.physicalEnd:(selectedCol===last.i?val('number')+tail:last.physicalEnd);
 $('trailingStatus').textContent=tail?(last.confirmed?'Hidden #'+(end-tail+1)+'–'+end:'Draft · '+tail+' after final visible pixel'):'No hidden end pixels';
 let locked=gridTesting||gridBusy;
 $('leadingMinus').disabled=locked||lead===0;
 $('leadingPlus').disabled=locked||(first.confirmed?lead+1>=first.end:lead+1>=limit);
 $('trailingMinus').disabled=locked||tail===0;
 $('trailingPlus').disabled=locked||(last.confirmed?tail+1>=last.physicalEnd-last.start+1:last.start>limit-tail-1);
 $('offsetHelp').textContent=first.confirmed||last.confirmed?'A confirmed endpoint change reclassifies pixels inside its existing electrical range. To extend the measured wire length, reopen the affected run first.':'Start and end offsets are added outside the visible runs; they are counted electrically but excluded from the visible grid.';
}
function adjustPanelOffset(which,delta){
 if(gridTesting||gridBusy)return;
 let r=getRecord(),a=columnLayout(),c=which==='leading'?a[0]:a.at(-1),n=val('number'),old=which==='leading'?leadingCount(r):trailingCount(r),next=old+delta;
 if(next<0)return;
 if(c.confirmed){
  if(which==='leading'?next>=c.end:next>=c.physicalEnd-c.start+1)return;
 }else{
  let run=selectedCol===c.i?Math.max(1,n-c.start+1):c.length;
  let needed=which==='leading'?next+run+c.turn:c.start-1+run+next;
  if(needed>val('length'))return;
  r.draftCounts??={};r.draftCounts[c.i+1]=run;
 }
 let selected=a[selectedCol],local=Math.max(1,n-selected.start+1);
 if(which==='leading')r.leadingHidden=next;else r.trailingHidden=next;
 // Keep preexisting manually marked addresses unchanged; export deduplicates.
 save();
 let updated=columnLayout()[selectedCol];
 let target=updated.confirmed?Math.min(updated.end,Math.max(updated.start,n)):Math.max(updated.start,Math.min(updated.start+local-1,updated.start+updated.max-1));
 setNumber(target,true);
}
$('leadingMinus').onclick=()=>adjustPanelOffset('leading',-1);
$('leadingPlus').onclick=()=>adjustPanelOffset('leading',1);
$('trailingMinus').onclick=()=>adjustPanelOffset('trailing',-1);
$('trailingPlus').onclick=()=>adjustPanelOffset('trailing',1);
function resolvedOffsets(r){
 let count=groupSizes[r.panel]?.reduce((a,b)=>a+b,0)||0,lead=leadingCount(r),tail=trailingCount(r),confirmed=count>0&&r.columnEnds.length===count,end=confirmed?r.columnEnds.at(-1):null;
 return [{position:'start',edge:descends(r,0)?'top':'bottom',hiddenCount:lead,confirmed:true,firstHiddenPixel:lead?1:null,lastHiddenPixel:lead||null},{position:'end',edge:descends(r,count-1)?'bottom':'top',hiddenCount:tail,confirmed,firstHiddenPixel:confirmed&&tail?end-tail+1:null,lastHiddenPixel:confirmed&&tail?end:null}];
}
function resolvedJunctions(r){
 let count=groupSizes[r.panel]?.reduce((a,b)=>a+b,0)||0;
 return Array.from({length:Math.max(0,count-1)},(_,i)=>{
  let hiddenCount=Number(r.junctionHidden?.[i+1])||0,confirmed=i<r.columnEnds.length,end=confirmed?r.columnEnds[i]:null;
  return {afterColumn:i+1,beforeColumn:i+2,position:descends(r,i)?'bottom':'top',hiddenCount,confirmed,firstHiddenPixel:confirmed&&hiddenCount?end-hiddenCount+1:null,lastHiddenPixel:confirmed&&hiddenCount?end:null};
 });
}
function exportRecord(r){
 let junctions=resolvedJunctions(r),panelOffsets=resolvedOffsets(r),hidden=[...new Set([...r.hidden,...[...junctions,...panelOffsets].flatMap(j=>j.confirmed?Array.from({length:j.hiddenCount},(_,i)=>j.firstHiddenPixel+i):[])])].sort((a,b)=>a-b);
 return {...r,orientation:corner(r),leadingHidden:leadingCount(r),trailingHidden:trailingCount(r),hidden,manualHidden:[...r.hidden],junctions,panelOffsets};
}
// Grid model: all visible pixels compacted into columns in actual wire order,
 // then mapped from the common lower edge of each individual panel.
function mappedPanel(r){
 if(!r)return null;
 let widths=groupSizes[r.panel],cols=widths?.reduce((a,b)=>a+b,0)||0,ends=r.columnEnds;
 if(!cols||!Array.isArray(ends)||ends.length!==cols)return null;
 let total=ends.at(-1),previous=leadingCount(r),hidden=exportRecord(r).hidden;
 if(!Number.isInteger(total)||total<1||total>8192||ends.some((e,i)=>!Number.isInteger(e)||e<=(ends[i-1]||0)))return null;
 if(r.lastPhysicalPixel!=null&&r.lastPhysicalPixel!==total)return null;
 let hide=new Set(hidden),columns=[];
 for(let i=0;i<cols;i++){
  let last=ends[i],turn=outgoingCount(r,i,cols);
  if(!Number.isInteger(turn)||turn<0||turn>=last-previous)return null;
  let wire=Array.from({length:last-previous-turn},(_,j)=>previous+j+1).filter(n=>!hide.has(n));
  // For descending columns, reverse the electrical order so index zero is the bottom.
  if(descends(r,i))wire.reverse();
  if(!wire.length||wire.length>512)return null;
  columns.push(wire);previous=last;
 }
 if(rightStart(r))columns.reverse();
 return {panel:r.panel,host:r.host,start:r.outputStart,length:r.configuredOutputLength,reverse:r.reversed,columns,total,hidden:hidden.filter(n=>n>=1&&n<=total),height:Math.max(...columns.map(c=>c.length)),visible:columns.reduce((k,c)=>k+c.length,0)};
}
// Verification must work before final confirmation. Never persist draft grid
// addresses as measured data, and never exceed the configured output.
function gridPanelResult(id){
 let r=records[id]||{panel:id,columnEnds:[],hidden:[]},current=id===Number($('panel').value);
 let est=estimates(id),confirmed=r.columnEnds.length;
 let host=current?$('host').value:r.host,start=current?val('offset'):r.outputStart,length=current?val('length'):r.configuredOutputLength,reverse=current?$('direction').value==='reverse':r.reversed;
 if(!host||!Number.isInteger(start)||start<0||!Number.isInteger(length)||length<1||length>8192||typeof reverse!=='boolean')return {error:'Set a controller and output assignment first.'};
 let prev=leadingCount(r),hide=new Set(exportRecord(r).hidden),columns=[],clipped=false,usedDraft=confirmed<est.length;
 if(prev>=length)return {error:'Start offset exceeds output length.'};
 let knownLast=Number.isInteger(r.lastPhysicalPixel)&&r.lastPhysicalPixel>(r.columnEnds.at(-1)||0)?r.lastPhysicalPixel:null;
 let draftLimit=Math.min(length,knownLast??(id===2?panel2Total:length));
 for(let i=0;i<est.length;i++){
  let count=outgoingCount(r,i,est.length),end;
  if(i<confirmed){
   end=r.columnEnds[i];if(!Number.isInteger(end)||end<=prev+count||end>length)return {error:'Confirmed column '+columnNumber(r,i)+' exceeds its assigned range or has no visible pixels.'};
  }else {
   if(prev>=draftLimit){columns.push([]);clipped=true;continue}
   let draft=Number(r.draftCounts?.[i+1]);
   let n=Number.isInteger(draft)&&draft>=1?draft+count:Math.max(est[i],count+1);
   end=Math.min(draftLimit,prev+n);
   if(end<prev+n){clipped=true;count=0}
  }
  for(let n=end-count+1;n<=end;n++)hide.add(n);
  let wire=Array.from({length:end-prev-count},(_,j)=>prev+j+1).filter(n=>!hide.has(n));if(descends(r,i))wire.reverse();
  if(wire.length>512)return {error:'Column '+columnNumber(r,i)+' is too long for a grid test.'};
  columns.push(wire);prev=end;
 }
 let visible=columns.reduce((n,c)=>n+c.length,0);
 if(!visible)return {error:'No visible mapped pixels within the configured output.'};
 let warnings=[];
 if(id===2 && prev!==panel2Total)warnings.push('Mapped '+prev+' of '+panel2Total+' physical pixels. Check output length and run counts.');
 if(usedDraft)warnings.push(confirmed+'/'+est.length+' columns confirmed; remaining addresses estimated');
 if(clipped)warnings.push('draft clipped to configured/recorded pixel limit');
 if(!usedDraft&&r.lastPhysicalPixel!=null&&r.lastPhysicalPixel!==prev)warnings.push('recorded last pixel #'+r.lastPhysicalPixel+' differs from mapped end #'+prev+'; using confirmed column ends for this test');
 if(rightStart(r))columns.reverse();
 return {map:{panel:id,host,start,length,reverse,columns,total:prev,hidden:[...hide].filter(n=>Number.isInteger(n)&&n>=1&&n<=prev),height:Math.max(...columns.map(c=>c.length)),visible,confirmed,expected:est.length,usedDraft,warnings}};
}
function selectedMaps(){return [...gridSelected].sort((a,b)=>a-b).map(id=>gridPanelResult(id).map).filter(Boolean)}
function gridColumn(m,x){
 const r=records[m.panel]||{panel:m.panel};
 return columnNumber(r,rightStart(r)?m.columns.length-1-x:x);
}
function gridDimensions(maps){return {w:maps.reduce((n,m)=>n+m.columns.length,0),h:Math.max(0,...maps.map(m=>m.height))}}
function gridMax(maps,pattern=$('gridPattern').value){let {w,h}=gridDimensions(maps);return pattern==='row'?h:pattern==='column'?w:pattern==='diagonal'?w+h-1:pattern==='checker'?2:1}
function gridColor(x,y,maps){
 let pattern=$('gridPattern').value,step=val('gridStep')-1;
 if(pattern==='all')return 'G';
 if(pattern==='column')return x===step?'W':'0';
 if(pattern==='row')return y===step?'W':'0';
 if(pattern==='checker')return (x+y+step)%2===0?'W':'G';
 if(pattern==='diagonal')return x+y===step?'W':'0';
 return '0'
}
function labelResult(box,result,m){box.title=result.error||m?.warnings.join('; ')||'Ready for verification'}
function updateGrid(){
 if(!gridPanelNodes.length){
  for(let i=1;i<=5;i++){
   let label=document.createElement('label');label.className='grid-panel-option';
   let box=document.createElement('input');box.type='checkbox';
   let span=document.createElement('span');label.append(box,span);$('gridPanels').append(label);
   box.onchange=()=>{if(box.checked)gridSelected.add(i);else gridSelected.delete(i);$('gridStep').value=1;updateGrid();saveView()};
   gridPanelNodes.push({box,span,id:i});
  }
 }
 for(let {box,span,id} of gridPanelNodes){
  let r=records[id],result=gridPanelResult(id),m=result.map,count=r?.columnEnds?.length||0,total=groupSizes[id].reduce((a,b)=>a+b,0);
  box.checked=gridSelected.has(id);box.disabled=gridTesting||gridBusy||(!m&&!box.checked);
  span.textContent='Panel '+id+' · '+(m?m.warnings.length?(count===total?'check total':count+'/'+total+' draft'):'ready':'needs setup');labelResult(box,result,m);
 }
 let maps=selectedMaps(),allReady=maps.length===gridSelected.size&&maps.length>0,dims=gridDimensions(maps);
 let max=Math.max(1,gridMax(maps));$('gridStep').max=max;$('gridStep').value=Math.max(1,Math.min(max,Math.floor(val('gridStep')||1)));
 let pattern=$('gridPattern').value;
 $('gridStepLabel').textContent=pattern==='row'?'Row from bottom':pattern==='column'?'Column from left':pattern==='diagonal'?'Diagonal':pattern==='checker'?'Checkerboard phase':'Position';
 $('gridStep').disabled=max===1;$('gridPrev').disabled=max===1||val('gridStep')<=1;$('gridNext').disabled=max===1||val('gridStep')>=max;
 $('gridSweep').disabled=!gridTesting||max===1;$('gridSweep').textContent=gridAuto?'Pause sweep':'Auto sweep';
 $('gridStart').disabled=!allReady||gridTesting||gridBusy;$('gridStop').disabled=!gridTesting&&!gridBusy;$('gridCurrent').disabled=gridTesting||gridBusy;
 $('gridReady').textContent=allReady?maps.length+' panel'+(maps.length===1?'':'s')+' · '+dims.w+' columns · '+dims.h+' rows max · '+maps.reduce((n,m)=>n+m.visible,0)+' visible pixels': 'Choose a panel or press Use current panel.';
 let messages=[...gridSelected].sort((a,b)=>a-b).flatMap(id=>{let r=gridPanelResult(id);return r.error?['Panel '+id+': '+r.error]:r.map.warnings.map(w=>'Panel '+id+': '+w+'.')});
 if(max===1)messages.push('All visible pixels is a static pattern. Choose a row, column, checkerboard or diagonal sweep to enable step controls.');
 $('gridDetails').textContent=messages.join('\n');
 for(let id of ['columnView','directView','recordsView','assignmentView'])$(id+'Body').inert=gridTesting||gridBusy;
 $('pixelFoldStop').hidden=!active||gridTesting;
 $('gridFoldStop').hidden=!gridTesting&&!gridBusy;
 for(let id of ['host','connect','panel','offset','length','direction','orientation'])if(gridTesting||gridBusy)$(id).disabled=true;
 let k=JSON.stringify([maps.map(m=>[m.panel,m.columns,m.warnings]),pattern,val('gridStep')]);
 if(k!==gridPreviewKey){
  gridPreviewKey=k;$('gridPreview').replaceChildren();let xo=0;
  for(let m of maps){
   let panel=document.createElement('div');panel.className='grid-panel-preview';let label=document.createElement('h3');label.textContent='Panel '+m.panel+(m.usedDraft?' · Draft':'');panel.append(label);
   let grid=document.createElement('div');grid.className='grid-dot-matrix';grid.style.gridTemplateColumns='repeat('+m.columns.length+', 9px)';
   for(let y=dims.h-1;y>=0;y--)for(let x=0;x<m.columns.length;x++){
    let n=m.columns[x][y],dot=document.createElement('span');dot.className='grid-pixel '+(n?gridColor(x+xo,y,maps):'empty');if(n)dot.title='Panel '+m.panel+' · column '+gridColumn(m,x)+' · row '+(y+1)+' · physical pixel '+n;grid.append(dot)
   }
   for(let x=0;x<m.columns.length;x++){let label=document.createElement('span');label.className='grid-col-label';label.textContent=gridColumn(m,x);grid.append(label)}
   panel.append(grid);$('gridPreview').append(panel);xo+=m.columns.length;
  }
 }
}
async function prepareGridSessions(maps){
 let controllers=new Map(),lookups=new Map(),xo=0;
 for(let m of maps){
  if(!m.host||!Number.isInteger(m.start)||!Number.isInteger(m.length)||m.start<0||m.length<m.total||typeof m.reverse!=='boolean')throw Error('Panel '+m.panel+' needs a saved controller/output assignment.');
  if(!lookups.has(m.host))lookups.set(m.host,await api('info',{host:m.host}));
  let dev=lookups.get(m.host),total=dev.leds?.count,key=dev.mac||dev.ip||m.host;
  if(!Number.isInteger(total)||total<1||total>8192||m.start+m.length>total)throw Error('Panel '+m.panel+' exceeds the configured controller range.');
  let c=controllers.get(key);
  if(!c){c={host:m.host,total,port:dev.udpport||21324,live:dev.live,panels:[]};controllers.set(key,c)}
  if(c.total!==total||c.panels.some(p=>m.start<p.start+p.length&&p.start<m.start+m.length))throw Error('Overlapping output assignments on '+m.host+'. Check saved panel offsets and configured lengths.');
  c.panels.push({...m,xo});xo+=m.columns.length;
 }
 return [...controllers.values()];
}
function gridPayload(c,maps){
 let frame=Array(c.total).fill('0');
 for(let m of c.panels){
  let index=n=>m.start+(m.reverse?m.length-n:n-1);
  for(let x=0;x<m.columns.length;x++)for(let y=0;y<m.columns[x].length;y++)frame[index(m.columns[x][y])]=gridColor(x+m.xo,y,maps);
  if($('gridHidden').checked)for(let n of m.hidden)frame[index(n)]='R';
 }
 return {panel3:c.panels.some(m=>m.panel===3&&m.start===0&&m.length===388),host:c.host,total:c.total,port:c.port,level:val('gridLevel'),pattern:frame.join('')};
}
async function startGrid(){
 if(gridBusy||gridTesting)return;let maps=selectedMaps();if(!maps.length||maps.length!==gridSelected.size){status('gridStatus','Select panels with valid output assignments. See the status above.',true);return}
 let uncertain=maps.flatMap(m=>m.warnings.map(w=>'Panel '+m.panel+': '+w));
 if(uncertain.length&&!confirm('Test the current preview mapping? It will not change your saved measurements.\n'+uncertain.join('\n')))return;
 if(active)await stop('Switching from counting to grid verification.');
 gridBusy=true;update();status('gridStatus','Checking controller assignments…');let ticket=++epoch;
 try{
  let sessions=await prepareGridSessions(maps);if(ticket!==epoch||document.hidden)return;
  if(sessions.some(c=>c.live)&&!confirm('A selected controller reports a live realtime stream. Stop other senders before continuing. Continue?'))return;
  gridSessions=sessions;gridTesting=true;active=true;gridAuto=false;gridBusy=false;update();gridTick(ticket);
 }catch(e){if(ticket===epoch)status('gridStatus',e.message,true)}
 finally{if(ticket===epoch){gridBusy=false;update()}}
}
// Account for the local HTTP request without queuing overlapping frames.
let json3=false, pending3=Promise.resolve(), last3="", heartbeat3=0;
function sendTest(path,frame){
 if(!frame.panel3Only)return api(path,frame);
 json3=true;
 const key=JSON.stringify(frame);
 if(key===last3 && performance.now()<heartbeat3)return;
 last3=key;heartbeat3=performance.now()+1500;
 return pending3=pending3.catch(()=>{}).then(()=>api(path,frame));
}
function release3(){
 if(!json3)return pending3;
 json3=false;last3="";
 return pending3=pending3.catch(()=>{}).then(()=>api('release3',{})).catch(err=>{
  status('testStatus','Panel 3 restore failed: '+err.message,true);
  status('gridStatus','Panel 3 restore failed: '+err.message,true);
 });
}
function nextFrameDelay(payload,started){
 return payload.panel3Only?Math.max(0,50-(performance.now()-started)):450;
}
async function gridTick(e){
 const started=performance.now();
 if(!gridTesting||!active||e!==epoch)return;
 let maps=selectedMaps();
 if(gridAuto&&Date.now()>=gridNextAt){let max=Math.max(1,gridMax(maps));$('gridStep').value=val('gridStep')%max+1;gridNextAt=Date.now()+1200;updateGrid()}
 try{
  const frames=gridSessions.map(c=>gridPayload(c,maps));
  const first=frames[0];
  first.panel3Only=frames.length===1 && maps.length===1 && first.panel3 && first.host==='quad2.local';
  await Promise.all(frames.map(frame=>sendTest('grid',frame)));
  if(e!==epoch||!gridTesting)return;
  status('gridStatus',first.panel3Only?'Panel 3 · JSON · verify the displayed pattern.':'Streaming '+gridSessions.length+' controller'+(gridSessions.length===1?'':'s')+' · '+maps.length+' panels · verify the displayed pattern.');
  timer=setTimeout(()=>gridTick(e),nextFrameDelay(first,started));
 }catch(err){if(e===epoch){stop('Grid transmission stopped.');status('gridStatus',err.message,true)}}
}
$('gridCurrent').onclick=()=>{if(gridTesting||gridBusy)return;gridSelected=new Set([Number($('panel').value)]);$('gridStep').value=1;updateGrid();saveView()};
$('gridStart').onclick=startGrid;
$('gridStop').onclick=()=>{gridBusy=false;stop('Grid stopped. WLED should resume its prior display within ~2 seconds.')};
$('gridPattern').onchange=()=>{$('gridStep').value=1;gridAuto=false;updateGrid();saveView()};$('gridHidden').onchange=saveView;$('quad1').oninput=saveView;$('quad2').oninput=saveView;
$('gridStep').oninput=updateGrid;
$('gridPrev').onclick=()=>{$('gridStep').value=val('gridStep')-1;updateGrid()};
$('gridNext').onclick=()=>{$('gridStep').value=val('gridStep')+1;updateGrid()};
$('gridSweep').onclick=()=>{gridAuto=!gridAuto;gridNextAt=Date.now()+1200;updateGrid()};
function renderRecords(){let r=getRecord(),resolved=exportRecord(r);$('records').replaceChildren();let p=document.createElement('p');p.textContent='Confirmed last: '+(r.lastPhysicalPixel??'not recorded')+' · Hidden: '+resolved.hidden.length+' · Columns: '+r.columnEnds.length;$('records').append(p);let q=document.createElement('p');q.className='muted';q.textContent='Hidden: '+(resolved.hidden.join(', ')||'—')+' | Column ends: '+(r.columnEnds.join(', ')||'—');$('records').append(q)}
function rangeError(){
 const s=settings();
 if(!info)return 'Connect to the controller first.';
 if(!Number.isInteger(s.start)||s.start<0||!Number.isInteger(s.length)||s.length<1||s.start+s.length>s.total)
  return 'Offset '+s.start+' plus length '+s.length+' must fit within '+s.total+' configured pixels.';
 if(!Number.isInteger(s.number)||s.number<1||s.number>s.length)return 'Select a physical pixel from 1 to '+s.length+'.';
 if(s.mode==='column' && s.columnStart>s.number)return 'Pixel '+s.number+' precedes this column. Select a column or enter the physical pixel again.';
 if(s.mode==='column' && s.number+s.turnCount>s.length)return 'Pixel '+s.number+' plus '+s.turnCount+' hidden pixels exceeds the output length of '+s.length+'.';
 return '';
}
function valid(){return !rangeError()}
function stop(reason='Stopped. WLED should resume its previous display within ~2 seconds.'){active=false;auto=false;gridTesting=false;gridAuto=false;gridSessions=[];epoch++;clearTimeout(timer);status('testStatus',reason);status('gridStatus',reason);update();return release3()}
async function tick(e){if(!active||e!==epoch)return;if(gridTesting)return gridTick(e);if(auto&&Date.now()>=scanAt){if(val('number')>=val('length'))auto=false;else setNumber(val('number')+1);scanAt=Date.now()+val('speed')}if(!valid()){stop('Invalid output or pixel range.');return}try{
 const started=performance.now(),frame=settings();
 frame.panel3Only=frame.panel3 && frame.host.trim()==='quad2.local';
 await sendTest('frame',frame);if(!active||e!==epoch)return;status('testStatus',frame.panel3Only?'Panel 3 · JSON · pixel '+frame.number:$('mode').value==='column'?'Filling column '+columnNumber(getRecord(),selectedCol)+' · pixels '+settings().columnStart+'–'+val('number'):'Sending realtime frames · visually verify pixel '+val('number'));timer=setTimeout(()=>tick(e),nextFrameDelay(frame,started))}catch(err){if(e!==epoch)return;stop('Transmission stopped: '+err.message);$('testStatus').classList.add('error')}}
$('connect').onclick=async()=>{
 const host=$('host').value.trim(),r=getRecord();
 info=null;update();status('connection','Connecting…');
 $('connect').disabled=true;
 try{
  const dev=await api('info',{host});
  let bus=null;
  if(r.panel===1 && host===$('quad1').value.trim()){
   bus=(await api('outputs',{host})).outputs.find(b=>b.output===1);
   if(!bus || bus.start!==0 || bus.length!==421 || bus.skip || typeof bus.reversed!=='boolean' || dev.leds.count<421)
    throw Error('Check Dig-Quad 1 output 1. Expected 421 pixels starting at offset 0.');
  }
  if(r.panel===2 && !r.outputNumber && host===$('quad1').value.trim()){
   bus=(await api('outputs',{host})).outputs.find(b=>b.output===2);
   if(!bus || !Number.isInteger(bus.start) || bus.start<0 || bus.length!==panel2Total ||
      bus.start+bus.length>dev.leds.count || bus.skip || typeof bus.reversed!=='boolean')
    throw Error('Cannot verify Panel 2. Check Dig-Quad 1 output 2 against the 851-pixel panel.');
  }
  if(r.panel===5 && host===$('quad2').value.trim()){
   bus=(await api('outputs',{host})).outputs.find(b=>b.output===3);
   if(!bus || bus.start!==793 || bus.length!==298 || bus.skip || typeof bus.reversed!=='boolean' || dev.leds.count<1091)
    throw Error('Check Dig-Quad 2 output 3. Expected 298 pixels starting at offset 793.');
  }
  if(r.panel===4 && host===$('quad2').value.trim()){
   bus=(await api('outputs',{host})).outputs.find(b=>b.output===2);
   if(!bus || bus.start!==388 || bus.length!==405 || bus.skip || typeof bus.reversed!=='boolean' || dev.leds.count<793)
    throw Error('Check Dig-Quad 2 output 2. Expected 405 pixels starting at offset 388.');
  }
  if(r.panel===3 && host==='quad2.local'){
   bus=(await api('outputs',{host})).outputs.find(b=>b.output===1);
   if(!bus || bus.start!==0 || bus.length!==388 || bus.skip || typeof bus.reversed!=='boolean' || dev.leds.count<388)
    throw Error('Check Dig-Quad 2 output 1. Expected 388 pixels starting at offset 0.');
  }
  if(host!==$('host').value.trim()||r!==getRecord())return;
  info=dev;
  if(bus){
   Object.assign(r,{host,controller:dev.name,outputNumber:bus.output,outputStart:bus.start,configuredOutputLength:bus.length,reversed:bus.reversed});
   save();
  }
  if(r.host===host&&Number.isInteger(r.outputStart)&&Number.isInteger(r.configuredOutputLength)&&r.outputStart+r.configuredOutputLength<=info.leds.count){
   $('offset').value=r.outputStart;$('length').value=r.configuredOutputLength;$('direction').value=r.reversed?'reverse':'forward';
  }else $('length').value=info.leds.count-val('offset');
  $('badge').textContent='WLED '+info.ver;
  restorePosition();
  status('connection',info.name+' · '+info.leds.count+' configured pixels · UDP '+info.udpport+(info.live?' · already receiving realtime data':'')+(info.leds.maxpwr===0?' · current limiter off':''));
  status('testStatus',rangeError()||(settings().panel3 && $('host').value.trim()==='quad2.local'?'Panel 3 · JSON ready. No pixels sent.':'Ready. No realtime frames sent.'),!valid());
 }catch(e){info=null;$('badge').textContent='Not connected';status('connection',e.message,true)}
 finally{update()}
};
$('host').oninput=()=>{info=null;$('badge').textContent='Not connected';update()};
$('start').onclick=()=>{const error=rangeError();if(error)return status('testStatus',error,true);if(info.live&&!confirm('WLED reported an existing realtime stream. Stop that source first. Continue anyway?'))return;active=true;auto=false;epoch++;update();tick(epoch)};
$('stop').onclick=()=>stop();$('scan').onclick=()=>{auto=!auto;scanAt=Date.now()+val('speed');update()};
document.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>setNumber(val('number')+Number(b.dataset.step)));
for(const id of ['length','offset','direction','mode'])$(id).oninput=update;
// Keep high output opt-in for each control on each page load.
function bindBrightness(id, label, limit){
 const slider=$(id);
 let approved=false;
 slider.value=Math.min(limit,val(id));
 let previous=slider.value;
 $(label).textContent=previous;
 slider.oninput=()=>{
  if(!approved && val(id)>limit){
   approved=confirm('Enable up to 100% brightness for this control until reload? Many LEDs may light at once. Only continue if your power supply, wiring and fuses support the load.');
   if(!approved)slider.value=previous;
  }
  previous=slider.value;
  $(label).textContent=previous;
  saveView();
 };
}
$('number').oninput=()=>{selectColumnForNumber();update()};
$('panel').onchange=()=>{let p=$('panel').value,r=records[p];$('estimate').textContent=p==='1'?'Panel 1 projected: 421 physical pixels. Verify direction using pixel 1 before counting.':'Verify the configured controller/output assignment and physical direction before counting.';if(r?.host){if(r.host!==$('host').value){$('host').value=r.host;info=null;$('badge').textContent='Not connected';status('connection','Connect to '+r.host+' to count this panel.')} $('offset').value=r.outputStart??0;$('length').value=r.configuredOutputLength??$('length').value;$('direction').value=r.reversed?'reverse':'forward'}if(gridSelected.size<=1||!selectedMaps().length){gridSelected.clear();gridSelected.add(Number(p))}restorePosition()};
$('last').onclick=()=>{if(!valid())return status('testStatus','Connect and choose a valid pixel before recording.',true);let r=capture();let c=columnLayout().at(-1),n=val('number');r.lastPhysicalPixel=(c.confirmed&&n===c.end)?c.physicalEnd:n;save();update();status('testStatus','Confirmed last physical pixel: '+r.lastPhysicalPixel)};
$('hidden').onclick=()=>{if(!valid())return;let r=capture(),n=val('number');r.hiddenColumnHints??={};if(r.hidden.includes(n)){r.hidden=r.hidden.filter(x=>x!==n);delete r.hiddenColumnHints[n]}else{r.hidden=[...r.hidden,n].sort((a,b)=>a-b);r.hiddenColumnHints[n]=selectedCol+1}save();update()};
$('boundary').onclick=confirmColumn;
$('undo').onclick=undoColumn;
$('confirmColumn').onclick=confirmColumn;
$('colUndo').onclick=undoColumn;
$('colNext').onclick=()=>chooseColumn(getRecord().columnEnds.length,null,true);
function adjustTurn(delta){
 let c=columnLayout()[selectedCol],r=getRecord(),n=val('number');
 if(!active||!valid()||!c.hasTurn||c.confirmed)return;
 let count=c.turn+delta;if(count<0||n+count>=val('length'))return;
 r=capture();r.draftCounts??={};r.draftCounts[selectedCol+1]=n-c.start+1;r.junctionHidden??={};r.junctionHidden[selectedCol+1]=count;save();chooseColumn(selectedCol);
}
$('turnMinus').onclick=()=>adjustTurn(-1);
$('turnPlus').onclick=()=>adjustTurn(1);
$('previewNext').onchange=update;
$('colHidden').onclick=()=>$('hidden').click();
$('colMinus').onclick=()=>stepColumn(selectedCol,-1);
$('colPlus').onclick=()=>stepColumn(selectedCol,1);
function download(name,data){let url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));let a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
$('export').onclick=()=>download('rockface-pixel-measurements.json',{format:'rockface-measurements-v1',indexConvention:'physical 1-based; outputStart 0-based',panels:Object.values(records).map(exportRecord),note:'Measurements, not final WLED 2D map. Column ends include outgoing hidden turn/end pixels; start offsets precede the first visible run. Unconfirmed junctions/end offsets have no resolved physical addresses.'});
function renderAssignments(){
 let root=$('assignmentSummary');root.replaceChildren();
 for(let id=1;id<=5;id++){
  let r=records[id],p=document.createElement('p');p.className='muted';
  p.textContent='Panel '+id+' → Dig-Quad '+(id<=2?1:2)+' / output '+(id<=2?id:id-2)+(r?.host&&r.configuredOutputLength?' · '+r.host+' · start '+r.outputStart+' · '+r.configuredOutputLength+' px'+(r.reversed?' · reversed':''):' · not assigned');
  root.append(p);
 }
 $('assignOutputs').disabled=active||gridBusy;
}
$('quad1').value=records[1]?.host||'quad1.local';
$('quad2').value=records[3]?.host||'';
$('assignOutputs').onclick=async()=>{
 if(active||gridBusy)return;
 let hosts=[$('quad1').value.trim(),$('quad2').value.trim()];
 if(!hosts[0]||!hosts[1]||hosts[0]===hosts[1])return status('assignmentStatus','Enter the two different Dig-Quad addresses.',true);
 $('assignOutputs').disabled=true;status('assignmentStatus','Reading output configurations…');
 try{
  let dev=await Promise.all(hosts.map(async host=>({host,info:await api('info',{host}),buses:(await api('outputs',{host})).outputs})));
  if(active||gridBusy)throw Error('Stop testing before assigning outputs.');
  if(dev[0].info.mac&&dev[0].info.mac===dev[1].info.mac)throw Error('Both addresses lead to the same controller.');
  let proposed={},summary=[];
  for(let id=1;id<=5;id++){
   let d=dev[id<=2?0:1],out=id<=2?id:id-2,b=d.buses[out-1],r=records[id]||{panel:id,columnEnds:[],hidden:[],lastPhysicalPixel:null};
   if(!b||!Number.isInteger(b.start)||!Number.isInteger(b.length)||b.start<0||b.length<1||b.start+b.length>d.info.leds.count)throw Error('Dig-Quad '+(id<=2?1:2)+' needs configured output '+out+'.');
   if((r.columnEnds.at(-1)||0)>b.length||(r.lastPhysicalPixel||0)>b.length)throw Error('Panel '+id+' recorded count exceeds output '+out+' length.');
   let q={...r,host:d.host,controller:d.info.name,outputNumber:out,outputStart:b.start,configuredOutputLength:b.length,reversed:Boolean(b.reversed)};
   proposed[id]=q;summary.push('P'+id+': '+d.host+' / output '+out+' / GPIO '+(b.pins||[]).join(',')+' / '+b.start+'–'+(b.start+b.length-1)+(b.skip?' / '+b.skip+' skipped LEDs':''));
  }
  for(let a of Object.values(proposed))for(let b of Object.values(proposed))if(a.panel<b.panel&&a.host===b.host&&a.outputStart<b.outputStart+b.configuredOutputLength&&b.outputStart<a.outputStart+a.configuredOutputLength)throw Error('Configured output ranges overlap.');
  if(!confirm('Use these configured output ranges? Verify the GPIO/output order matches your physical wiring.\n'+summary.join('\n')))return;
  records={...records,...proposed};save();$('panel').onchange();renderAssignments();status('assignmentStatus','Saved five panel assignments. WLED settings were not changed.');
 }catch(e){status('assignmentStatus',e.message,true)}
 finally{$('assignOutputs').disabled=active||gridBusy}
};
function normalizeImport(data){
 if(!data||data.format!=='rockface-measurements-v1'||!Array.isArray(data.panels)||data.panels.length<1||data.panels.length>5)throw Error('Choose a Rockface measurements JSON export.');
 let out={};
 for(let raw of data.panels){
  let id=raw?.panel,groups=groupSizes[id],max=groups?.reduce((a,b)=>a+b,0);
  if(!Number.isInteger(id)||!groups||out[id]||!Array.isArray(raw.columnEnds)||raw.columnEnds.length>max)throw Error('Invalid or duplicate panel.');
  let ends=raw.columnEnds;if(ends.some((n,i)=>!Number.isInteger(n)||n<1||n>8192||n<=(ends[i-1]||0)))throw Error('Invalid column ends in panel '+id+'.');
  let r={panel:id,columnEnds:[...ends],hidden:[],lastPhysicalPixel:raw.lastPhysicalPixel??null,junctionHidden:{},draftCounts:{},hiddenColumnHints:{}};
  if(r.lastPhysicalPixel!==null&&(!Number.isInteger(r.lastPhysicalPixel)||r.lastPhysicalPixel<1||r.lastPhysicalPixel>8192))throw Error('Invalid last pixel.');
  for(let [field,limit,min] of [['junctionHidden',max-1,0],['draftCounts',max,1]]){
   for(let [k,v] of Object.entries(raw[field]||{})){let n=Number(k);if(!Number.isInteger(n)||n<1||n>limit||!Number.isInteger(v)||v<min||v>8192)throw Error('Invalid '+field+' in panel '+id);r[field][n]=v}
  }
  for(let field of ['leadingHidden','trailingHidden']){let n=raw[field]??0;if(!Number.isInteger(n)||n<0||n>8191)throw Error('Invalid panel offset.');r[field]=n}
  for(let i=0;i<ends.length;i++)if(outgoingCount(r,i,max)>=ends[i]-(ends[i-1]||leadingCount(r)))throw Error('A junction or panel offset exceeds its run.');
  let source=raw.manualHidden??raw.hidden??[];if(!Array.isArray(source)||source.some(n=>!Number.isInteger(n)||n<1||n>8192))throw Error('Invalid hidden pixels.');
  let junctionSet=new Set([...resolvedJunctions(r),...resolvedOffsets(r)].flatMap(j=>j.confirmed?Array.from({length:j.hiddenCount},(_,i)=>j.firstHiddenPixel+i):[]));
  r.hidden=[...new Set(source.filter(n=>raw.manualHidden!=null||!junctionSet.has(n)))].sort((a,b)=>a-b);
  for(let [k,v] of Object.entries(raw.hiddenColumnHints||{}))if(r.hidden.includes(Number(k))&&Number.isInteger(v)&&v>=1&&v<=max)r.hiddenColumnHints[k]=v;
  if(raw.orientation!=null){
   if(!starts.includes(raw.orientation))throw Error('Invalid panel wiring start.');
   r.orientation=raw.orientation;
  }else if(records[id]?.orientation)r.orientation=corner(records[id]);
  if(raw.host!=null){if(typeof raw.host!=='string'||raw.host.length>253||!(/^[A-Za-z0-9.\-]+$/).test(raw.host))throw Error('Invalid controller hostname.');r.host=raw.host}
  if(raw.controller!=null)r.controller=String(raw.controller).slice(0,200);if(Number.isInteger(raw.outputNumber)&&raw.outputNumber>=1&&raw.outputNumber<=4)r.outputNumber=raw.outputNumber;
  for(let field of ['outputStart','configuredOutputLength'])if(raw[field]!=null){if(!Number.isInteger(raw[field])||raw[field]<(field==='outputStart'?0:1)||raw[field]>8192)throw Error('Invalid output assignment.');r[field]=raw[field]}
  if(raw.reversed!=null){if(typeof raw.reversed!=='boolean')throw Error('Invalid direction.');r.reversed=raw.reversed}
  // Panel 1's historical last-pixel observation can exceed its current bus.
  const historicalMarker=id===1 && r.outputStart===0 && r.configuredOutputLength===421;
  if(r.configuredOutputLength!=null&&((ends.at(-1)||0)>r.configuredOutputLength||(!historicalMarker && (r.lastPhysicalPixel||0)>r.configuredOutputLength)||r.leadingHidden+r.trailingHidden>=r.configuredOutputLength))throw Error('Measurements exceed configured output length.');
  out[id]=r;
 }
 return out;
}
$('import').onclick=()=>{if(active||gridBusy)return status('testStatus','Stop realtime testing before importing.',true);$('importFile').click()};
$('importFile').onchange=async()=>{
 let file=$('importFile').files?.[0];if(!file)return;
 try{
  if(file.size>1000000)throw Error('Import file is too large.');
  let imported=normalizeImport(JSON.parse(await file.text())),ids=Object.keys(imported);
  if(active||gridBusy)throw Error('Stop realtime testing before importing.');
  let overlaps=ids.filter(id=>records[id]?.columnEnds?.length||records[id]?.hidden?.length||leadingCount(records[id]||{})||trailingCount(records[id]||{})||Object.keys(records[id]?.draftCounts||{}).length||Object.keys(records[id]?.junctionHidden||{}).length);
  if(overlaps.length&&!confirm('Replace existing measurements for panel(s) '+overlaps.join(', ')+'? Other panels will be preserved.'))return;
  for(let id of ids)delete positions[id];records={...records,...imported};save();$('quad1').value=records[1]?.host||$('quad1').value;$('quad2').value=records[3]?.host||$('quad2').value;gridSelected=new Set(ids.map(Number).filter(id=>mappedPanel(records[id])));if(!gridSelected.size)gridSelected.add(Number($('panel').value));$('panel').onchange();
  status('testStatus','Imported panel(s) '+ids.join(', ')+'.');status('gridStatus','Imported measurements. Select finalized panels to test.');
 }catch(e){status('testStatus','Import failed: '+e.message,true)}
 finally{$('importFile').value=''}
};
$('restartApp').onclick=async()=>{
 if(!confirm('Restart the Python app using the script currently saved on your Mac? Any running LED test will stop.'))return;
 save();saveView();await stop('App restarting. WLED should resume its previous display.');
 const button=$('restartApp'), message=$('restartStatus');
 button.disabled=true;message.hidden=false;message.classList.remove('error');message.textContent='Restarting app…';
 try{
  await api('restart',{});
  for(let i=0;i<40;i++){
   await new Promise(resolve=>setTimeout(resolve,500));
   try{
    const r=await fetch('/health',{cache:'no-store',signal:AbortSignal.timeout(1500)});
    if(r.ok&&(await r.json()).boot!==bootId){location.reload();return}
   }catch{}
  }
  throw Error('Restart not confirmed. Refresh this page or check Terminal.');
 }catch(e){message.textContent=e.message;message.classList.add('error');button.disabled=false}
};
$('backup').onclick=async()=>{try{download('wled-state-backup.json',await api('state',{host:$('host').value}))}catch(e){status('testStatus',e.message,true)}};
document.addEventListener('visibilitychange',()=>{if(document.hidden&&active)stop('Paused because app was hidden. Resume manually.')});window.addEventListener('pagehide',()=>{saveView();active=false;epoch++});
try{
 let saved=JSON.parse(localStorage.getItem('rockface-counter-view-v1')||'null');
 if(saved){
  if(saved.positions && typeof saved.positions==='object')positions=saved.positions;
  if(groupSizes[saved.panel])$('panel').value=saved.panel;
  for(let id of ['host','offset','length','direction','level','mode','gridPattern','gridLevel','quad1','quad2'])if(saved[id]!==undefined)$(id).value=saved[id];
  if(Array.isArray(saved.gridSelected))gridSelected=new Set(saved.gridSelected.filter(id=>groupSizes[id]));
  $('gridHidden').checked=Boolean(saved.gridHidden);
 }
}catch{}
// Collapsing a section leaves its controls and measurement state intact.
$('pixelFoldStop').onclick=()=>$('stop').click();
$('gridFoldStop').onclick=()=>$('gridStop').click();
const folds=[...document.querySelectorAll('main > section > details.fold, main > details')];
function syncFolds(){
 const anyOpen=folds.some(f=>f.open);
 $('toggleAll').textContent=anyOpen?'Collapse all':'Expand all';
 $('toggleAll').setAttribute('aria-expanded',String(anyOpen));
}
$('toggleAll').onclick=()=>{
 const expand=!folds.some(f=>f.open);
 for(const fold of folds)fold.open=expand;
 syncFolds();
};
for(const fold of folds){
 const id=fold.parentElement.id||'testingNotes', key='rockface-fold-v1-'+id;
 try{const state=localStorage.getItem(key);if(state!==null)fold.open=state==='open'}catch{}
 fold.ontoggle=()=>{
  syncFolds();
  try{localStorage.setItem(key,fold.open?'open':'closed')}catch{}
  if(fold.open && id==='columnView'){
   const box=columnNodes[selectedCol]?.box, scroller=$('facadeScroller');
   if(box)scroller.scrollLeft=box.offsetLeft+(box.offsetWidth-scroller.clientWidth)/2;
  }
 };
}
syncFolds();
bindBrightness('level','pct',13);
bindBrightness('gridLevel','gridPct',5);
$('panel').onchange();
</script></body></html>"""
class Handler(BaseHTTPRequestHandler):
    def send(self,status,data,kind="application/json"):
        if not isinstance(data,bytes): data=json.dumps(data).encode()
        self.send_response(status); self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","no-referrer");self.send_header("X-Frame-Options","DENY");self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(data)
    def trusted_request(self):
        try:
            peer=ipaddress.IPv4Address(self.client_address[0])
            raw=self.headers.get("Host","")
            host=urllib.parse.urlsplit("http://"+raw).hostname
            if host=="localhost": host="127.0.0.1"
            dest=ipaddress.IPv4Address(host)
            return (peer.is_loopback or any(peer in net for net in NETWORKS)) and (dest.is_loopback or any(dest in net for net in NETWORKS))
        except (ValueError,TypeError):return False
    def do_GET(self):
        if not self.trusted_request():return self.send(403,{"error":"Private LAN access only."})
        path=urllib.parse.urlsplit(self.path).path
        if path=="/" or re.fullmatch(r"/[A-Za-z0-9_-]{24}/?",path):
            disabled="" if ipaddress.IPv4Address(self.client_address[0]).is_loopback else 'disabled aria-label="Restart app (use localhost on the host Mac)"'
            self.send(200,PAGE.replace("__TOKEN__",TOKEN).replace("__BOOT_ID__",BOOT_ID).replace("__RESTART_DISABLED__",disabled).encode(),"text/html; charset=utf-8")
        elif path=="/health":
            self.send(200,{"boot":BOOT_ID})
        else: self.send(404,{"error":"Use the private URL printed in Terminal."})
    def do_POST(self):
        try:
            if not self.trusted_request():return self.send(403,{"error":"Private LAN access only."})
            origin=self.headers.get("Origin")
            if origin and origin!="http://"+self.headers.get("Host",""):return self.send(403,{"error":"Cross-origin requests are not allowed."})
            if not self.path.startswith("/"+TOKEN+"/"): return self.send(404,{"error":"Invalid session."})
            if self.headers.get("Content-Type","").split(";")[0]!="application/json": return self.send(415,{"error":"JSON required."})
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=32768: raise ValueError("Invalid request size.")
            d=json.loads(self.rfile.read(size));action=self.path.rsplit("/",1)[-1]
            if action=="restart":
                if not ipaddress.IPv4Address(self.client_address[0]).is_loopback:
                    return self.send(403,{"error":"Restart from localhost on the Mac running the utility."})
                if origin!="http://"+self.headers.get("Host",""):
                    return self.send(403,{"error":"Restart must be requested by the local app page."})
                if d!={}: return self.send(400,{"error":"Restart accepts no arguments."})
                with self.server.restart_lock:
                    if self.server.restart_requested:
                        return self.send(409,{"error":"Restart already in progress."})
                    try:
                        compile(SCRIPT_PATH.read_bytes(),str(SCRIPT_PATH),"exec")
                    except (OSError,SyntaxError,ValueError) as e:
                        return self.send(400,{"error":"Cannot restart: saved Python script is not readable or valid: "+str(e)})
                    self.server.restart_requested=True
                    try:
                        self.send(200,{"restarting":True})
                        self.wfile.flush()
                    finally:
                        self.server.shutdown()
                return
            if action=="release3":
                panel3_test.stop()
                return self.send(200,{"released":True})
            ip=local_host(d["host"])
            if action=="info": result=read_wled(ip,"/json/info")
            elif action=="state": result=read_wled(ip,"/json/state")
            elif action=="outputs":
                cfg=read_wled(ip,"/json/cfg")
                buses=cfg.get("hw",{}).get("led",{}).get("ins",[])
                result={"outputs":[{"output":i+1,"start":b.get("start"),"length":b.get("len"),"reversed":b.get("rev",False),"pins":b.get("pin",[]),"skip":b.get("skip",0)} for i,b in enumerate(buses) if isinstance(b,dict)]}
            elif action=="grid":
                frame=make_grid_frame(int(d["total"]),d["pattern"],int(d["level"]))
                transmit(ip,d,frame);result={"sent":True}
            elif action=="frame":
                frame=make_frame(int(d["total"]),int(d["start"]),int(d["length"]),int(d["number"]),bool(d["reverse"]),d["mode"],int(d["level"]),int(d.get("columnStart",1)),int(d.get("turnCount",0)),bool(d.get("previewNext",False)),int(d.get("establishedEnd",0)),d.get("hiddenPixels",[]))
                transmit(ip,d,frame);result={"sent":True}
            else:return self.send(404,{"error":"Invalid action."})
            self.send(200,result)
        except Exception as e:self.send(400,{"error":str(e)})
    def log_message(self,*args): pass
def main():
    p=argparse.ArgumentParser(description=__doc__);group=p.add_mutually_exclusive_group();group.add_argument("--lan",dest="lan",action="store_true",help="Allow trusted LAN devices (default).");group.add_argument("--local-only",dest="lan",action="store_false",help="Only allow this computer.");p.set_defaults(lan=True);p.add_argument("--port",type=int,default=8765);args=p.parse_args()
    addr="0.0.0.0" if args.lan else "127.0.0.1"
    server=ThreadingHTTPServer((addr,args.port),Handler)
    server.restart_lock=threading.Lock()
    server.restart_requested=False
    print(f"Open on this Mac: http://127.0.0.1:{args.port}/")
    if args.lan:
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:s.connect((DEFAULT,21324));local=s.getsockname()[0]
            print(f"Open from any device on your private LAN: http://{local}:{args.port}/")
        except OSError: print("Find the Mac's IP in System Settings > Wi-Fi > Details, and replace 127.0.0.1 in the URL.")
    print("Keep Terminal open. Ctrl+C stops server. Do not expose this service to the internet.",flush=True)
    threading.Thread(target=panel3_test.watchdog,daemon=True).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        server.server_close()
        panel3_test.stop()
    if server.restart_requested:
        print("Restarting from the saved Python script ...",flush=True)
        os.execv(sys.executable,[sys.executable,str(SCRIPT_PATH),*sys.argv[1:]])
if __name__=="__main__":main()
