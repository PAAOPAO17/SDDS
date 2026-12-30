"""Adds FPS level lines to PhoneDeck's Live FPS graph (pages/mono.html). Usage: python fps_levels.py <in> <out>. Changes nothing unless every spot is found exactly once."""
import sys
from pathlib import Path
R = [
('function line(cv,rd,H,lo,hi,n){', 'function line(cv,rd,H,lo,hi,n,gr){'),
('y=v=>h-16-(v-lo)/(hi-lo||1)*(h-92),x=i=>(W-46)*(i+n-H.length)/(n-1);', 'gx=gr?40:0,y=v=>h-16-(v-lo)/(hi-lo||1)*(h-(gr?52:92)),x=i=>gx+(W-46-gx)*(i+n-H.length)/(n-1);'),
('c.strokeStyle=c.fillStyle=ink;c.lineJoin=c.lineCap="round";c.beginPath();H.forEach', 'c.strokeStyle=c.fillStyle=ink;c.lineJoin=c.lineCap="round";if(gr){c.lineWidth=1;c.textBaseline="middle";c.textAlign="right";c.font="500 13px Geist,system-ui";for(const v of gr){const Y=Math.round(y(v))+.5;c.globalAlpha=.14;c.beginPath();c.moveTo(gx,Y);c.lineTo(W,Y);c.stroke();c.globalAlpha=.62;c.fillText(v,gx-9,Y)}c.globalAlpha=1}c.beginPath();H.forEach'),
('c.globalAlpha=.07;c.fill();if(rd)', 'c.globalAlpha=.07;c.fill();if(gr){const Y=y(H[e]),t=Math.round(H[e])+" FPS";c.globalAlpha=1;c.font="600 14px Geist,system-ui";c.textAlign="right";c.lineWidth=5;c.strokeStyle=getComputedStyle(cv.parentNode).backgroundColor;const ty=Y<34?Y+21:Y-20;c.strokeText(t,W-12,ty);c.fillText(t,W-12,ty)}if(rd)'),
('H,0,Math.max(...H)*1.05,120)},ring:()=>({pr:sh/hi', 'H,0,TOP(H),120,LV(TOP(H)))},ring:()=>({pr:sh/hi'),
('"Live FPS":()=>{const H=[];let', '"Live FPS":()=>{const H=[],TOP=H=>Math.max(66,Math.max(...H)*1.05),LV=t=>(t<100?[30,60]:t<200?[30,60,120,165]:t<300?[60,120,180,240]:[60,120,240,360,480]).filter(v=>v<=t);let'),
]
b = Path(sys.argv[1]).read_bytes()
for old, new in R:
    if b.count(old.encode()) != 1: sys.exit(f"found {b.count(old.encode())} times, nothing written: {old[:50]}")
    b = b.replace(old.encode(), new.encode())
Path(sys.argv[2]).write_bytes(b); print("ok")
