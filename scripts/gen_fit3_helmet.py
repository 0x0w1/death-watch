#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""gen_fit3_helmet.py: the rotating power-armour helmets of the Fit3 firmware mode, one per chapter theme, as LVGL 8 image files for /nand/system/image/.

    python3 -I scripts/gen_fit3_helmet.py <outdir>      # writes the frames (needs numpy and Pillow; about a minute)

A Mk VII-style helmet (snub-nosed, a pronounced brow over scowling lenses, a face grille narrowing to the chin, respirators either side of it with ribbed breathing
tubes round to the aural sensors) is modelled as a signed distance field, sphere-traced at 6x and reduced to a 64 x 74 sprite in pixel-art style: a five-tone
ramp per material (shadows towards blue, lights towards warm), dithering only at the band edges, a dark outline. The chapter changes the armour, trim and lens
colours and the forehead emblem (simplified shapes, not the official artwork). FRAMES frames turn it once around; frame 0 faces forward.
A frame is lv_img_header_t (cf 4, LV_IMG_CF_TRUE_COLOR) + RGB565 little endian on black, the format scripts/gen_fit3_fx.py uses and the firmware's LVGL draws.
Deterministic: the same frames on every run."""
import math, colorsys, os, struct, sys
import numpy as np
from PIL import Image

def length(*a): return np.sqrt(sum(x*x for x in a))
def sd_ellipsoid(x,y,z,r):
    k0=length(x/r[0],y/r[1],z/r[2]); k1=length(x/r[0]**2,y/r[1]**2,z/r[2]**2)
    return k0*(k0-1.0)/np.maximum(k1,1e-6)
def sd_box(x,y,z,b,r=0.0):
    qx,qy,qz=np.abs(x)-b[0],np.abs(y)-b[1],np.abs(z)-b[2]
    return length(np.maximum(qx,0),np.maximum(qy,0),np.maximum(qz,0))+np.minimum(np.maximum(qx,np.maximum(qy,qz)),0)-r
def sd_cyl_z(x,y,z,r,h):                      # cylinder along z
    d0=length(x,y)-r; d1=np.abs(z)-h
    return np.minimum(np.maximum(d0,d1),0)+length(np.maximum(d0,0),np.maximum(d1,0))
def sd_cyl_x(x,y,z,r,h): return sd_cyl_z(y,z,x,r,h)
def smin(a,b,k):
    h=np.clip(0.5+0.5*(b-a)/k,0,1); return b*(1-h)+a*h-k*h*(1-h)
def smax(a,b,k): return -smin(-a,-b,k)

def sd_capsule(x,y,z,a,b,r):
    pax,pay,paz=x-a[0],y-a[1],z-a[2]; bax,bay,baz=b[0]-a[0],b[1]-a[1],b[2]-a[2]
    h=np.clip((pax*bax+pay*bay+paz*baz)/(bax*bax+bay*bay+baz*baz),0,1)
    return length(pax-bax*h,pay-bay*h,paz-baz*h)-r, h
def tube(x,y,z,p0,p1,p2,r,n=10):
    """distance to a tube along the quadratic bezier p0-p1-p2, and the arc position (0..1) of the closest point"""
    pts=[tuple((1-t)**2*p0[i]+2*(1-t)*t*p1[i]+t*t*p2[i] for i in range(3)) for t in np.linspace(0,1,n+1)]
    best=np.full(x.shape,1e9); arc=np.zeros(x.shape)
    for k in range(n):
        d,h=sd_capsule(x,y,z,pts[k],pts[k+1],r)
        sel=d<best; best=np.where(sel,d,best); arc=np.where(sel,(k+h)/n,arc)
    return best, arc
def rot_xy(x,y,a):
    c,s_=math.cos(a),math.sin(a); return c*x-s_*y, s_*x+c*y
def parts(x,y,z):
    """Mk VII-style helmet. y down, z towards the viewer"""
    P={}
    P["dome"]=sd_ellipsoid(x,y+0.20,z+0.04,(0.80,0.86,0.86))
    w=0.66-0.50*np.clip((y-0.05)/0.90,0,1)                                   # faceplate narrows to the chin
    face=sd_box(x/(w/0.64),y-0.38,z-0.10,(0.64,0.46,0.70),0.16)*np.minimum(1,w/0.64)
    P["face"]=smax(face, sd_ellipsoid(x,y-0.15,z-0.05,(0.86,1.12,0.92)),0.10)
    # V brow: two slanted bars meeting low at the centre
    b=1e9
    for sgn in (-1,1):
        bx,by=rot_xy(x-sgn*0.26,y+0.10,sgn*0.38)
        b=np.minimum(b, sd_box(bx,by,z-0.79,(0.31,0.075,0.12),0.045))
    P["brow"]=b
    # grille: a protruding shield shape below the eyes, pointing down
    t=np.clip((y-0.12)/0.80,0,1); hw=0.36-0.28*t
    P["grille"]=sd_box(x/(hw/0.36),y-0.52,z-0.82,(0.36,0.40,0.11),0.04)*np.minimum(1,hw/0.36)
    # respirators: big dark discs on the lower cheeks, turned a little outwards
    r=1e9
    for sgn in (-1,1):
        rx,rz=rot_xy(x-sgn*0.50,z-0.60,-sgn*0.45)
        r=np.minimum(r, sd_cyl_z(rx,y-0.62,rz,0.19,0.12))
    P["resp"]=r
    # hoses: ribbed dark tubes from the respirators back along the jaw
    hz=np.full(np.shape(x),1e9); arc=np.zeros(np.shape(x))
    for sgn in (-1,1):
        d,a=tube(x,y,z,(sgn*0.60,0.70,0.48),(sgn*0.98,0.78,0.30),(sgn*0.90,0.30,0.02),0.085)
        sel=d<hz; hz=np.where(sel,d,hz); arc=np.where(sel,a,arc)
    P["hose"]=hz; P["hose_arc"]=arc
    # aural sensors: dark discs on the sides
    P["ears"]=np.minimum(sd_cyl_x(x-0.78,y-0.18,z+0.05,0.20,0.08),sd_cyl_x(x+0.78,y-0.18,z+0.05,0.20,0.08))
    # eye sockets and slanted lenses
    sk=1e9; ln=1e9
    for sgn in (-1,1):
        ex,ey=rot_xy(x-sgn*0.27,y-0.02,sgn*0.30)
        sk=np.minimum(sk, sd_ellipsoid(ex,ey,z-0.82,(0.23,0.12,0.22)))
        ln=np.minimum(ln, sd_ellipsoid(ex,ey-0.01,z-0.70,(0.21,0.09,0.13)))
    P["sockets"]=sk; P["lenses"]=ln
    return P
def sdf(x,y,z):
    P=parts(x,y,z)
    d=smin(P["dome"],P["face"],0.22)
    d=smin(d,P["brow"],0.05); d=smin(d,P["grille"],0.04)
    d=np.minimum(d,P["resp"]); d=np.minimum(d,P["hose"]); d=np.minimum(d,P["ears"])
    d=smax(d,-P["sockets"],0.03); d=np.minimum(d,P["lenses"])
    d=np.maximum(d,-sd_box(x,y-1.12,z+0.10,(0.50,0.16,0.50)))
    return d
EMBLEM_BOX=(-0.34,-0.74,0.34,-0.28)                  # x0, y0, x1, y1 on the forehead (front view)
MAT_NAMES=["armour","trim","eye","grille","metal","dark","second"]
def material(x,y,z, emblem=None):
    P=parts(x,y,z); m=np.zeros(x.shape,np.int8); e=1.6e-2
    g=(P["grille"]<e)&(z>0.84)
    t=np.clip((y-0.12)/0.80,0,1); hw=0.29-0.23*t
    inner=g&(np.abs(x)<hw)&(y>0.20)&(y<0.86)
    # diagonal slats: two columns sloping down and outwards, a ridge in the middle
    k=((y-0.20)-0.55*np.abs(x))/0.12
    slot=inner&(np.abs(x)>0.07)&((k-np.floor(k))<0.50)
    m[g]=0; m[slot]=5
    # respirators: metal rim, dark centre with radial slots
    for sgn in (-1,1):
        rx,rz=rot_xy(x-sgn*0.50,z-0.60,-sgn*0.45); ry=y-0.62
        on=P["resp"]<e; rr=np.sqrt(rx*rx+ry*ry); ang=np.arctan2(ry,rx)
        near=on&(np.abs(rx)<0.25)&(np.abs(ry)<0.25)&(rz>0.0)
        m[near&(rr>=0.125)]=4
        m[near&(rr<0.125)]=5
        m[near&(rr<0.11)&(((ang/(math.pi/4)) % 1.0)<0.35)]=3
        m[on&~near]=5
    # hoses: ribbed
    hose=P["hose"]<e; m[hose]=5; m[hose&((np.floor(P["hose_arc"]*14).astype(int))%2==0)]=3
    # aural sensors: metal rim, dark centre
    ears=P["ears"]<e; m[ears]=5
    for sgn in (-1,1): m[ears&(np.abs(x-sgn*0.86)<0.03)&(np.sqrt((y-0.18)**2+(z+0.05)**2)>0.13)]=4
    # shadow inside the eye sockets, under the brow
    m[(P["sockets"]<0.035)&(P["lenses"]>e+0.01)&(P["brow"]>e)]=5
    m[P["lenses"]<e+0.01]=2
    if emblem is not None:
        x0,y0,x1,y1=EMBLEM_BOX; H_,W_=emblem.shape
        inbox=(P["dome"]<e)&(z>0.40)&(x>x0)&(x<x1)&(y>y0)&(y<y1)
        ii=np.clip(((x-x0)/(x1-x0)*W_).astype(int),0,W_-1); jj=np.clip(((y-y0)/(y1-y0)*H_).astype(int),0,H_-1)
        m[inbox & (emblem[jj,ii]==1)]=1; m[inbox & (emblem[jj,ii]==2)]=6
    return m
def ramp(rgb, n=5):
    """a pixel-art colour ramp: darker tones shift towards blue/violet and lose saturation, lighter ones towards warm and gain light"""
    r,g,b=[c/255 for c in rgb]; h,l,s=colorsys.rgb_to_hls(r,g,b); out=[]
    for i in range(n):
        t=i/(n-1)                                           # 0 dark .. 1 light
        hh=(h+(0.66-h)*0.10*(1-t) + (0.12-h)*0.06*t)%1.0
        ll=0.10+0.72*(l*(0.35+0.95*t)); ss=min(1,s*(0.75+0.35*t))
        out.append(tuple(int(255*c) for c in colorsys.hls_to_rgb(hh,min(ll,0.92),ss)))
    return out
def render(ang, pal, W=48, H=56, SS=6, zoom=1.10, emblem=None):
    w,h=W*SS,H*SS
    u=(np.arange(w)+0.5)/w*2-1; v=(np.arange(h)+0.5)/h*2-1
    U,V=np.meshgrid(u*zoom,v*zoom*(H/W)+0.14)
    ca,sa=math.cos(ang),math.sin(ang)
    sx,sy=U.ravel(),V.ravel(); t=np.zeros_like(sx); alive=np.ones_like(sx,bool); hit=np.zeros_like(sx,bool)
    for _ in range(90):
        vz=3.0-t; x=ca*sx-sa*vz; z=sa*sx+ca*vz
        d=sdf(x,sy,z)
        newhit=alive&(d<0.002); hit|=newhit; alive&=~newhit
        t=np.where(alive,t+np.maximum(d,0.004),t); alive&=t<6
    vz=3.0-t; X=ca*sx-sa*vz; Z=sa*sx+ca*vz; Y=sy
    e=1.2e-2
    nx=sdf(X+e,Y,Z)-sdf(X-e,Y,Z); ny=sdf(X,Y+e,Z)-sdf(X,Y-e,Z); nz=sdf(X,Y,Z+e)-sdf(X,Y,Z-e)
    nl=np.maximum(length(nx,ny,nz),1e-9); nx,ny,nz=nx/nl,ny/nl,nz/nl
    vnx,vny,vnz=ca*nx+sa*nz, ny, -sa*nx+ca*nz                # to view space
    L=np.array([-0.55,-0.60,0.58]); L/=np.linalg.norm(L)
    dif=np.clip(vnx*L[0]+vny*L[1]+vnz*L[2],0,1)
    ao=np.ones_like(dif)
    for k in range(1,5):
        dd=0.05*k; ao-=(dd-sdf(X+nx*dd,Y+ny*dd,Z+nz*dd))*(0.22/k)
    ao=np.clip(ao,0.25,1)
    rim=np.clip(1-vnz,0,1)**3*0.35
    Hh=L+np.array([0,0,1]); Hh/=np.linalg.norm(Hh); spec=np.clip(vnx*Hh[0]+vny*Hh[1]+vnz*Hh[2],0,1)**28
    shade=0.18+0.82*dif*ao+rim*0.6
    m=material(X,Y,Z,emblem)
    shade=np.where(m==2,0.85+0.15*dif,shade); spec=np.where(m==2,0,spec)
    depth=np.where(hit,t,9)
    # reduce SSxSS blocks: coverage, majority material, mean shade, max spec, mean depth
    def blk(a): return a.reshape(H,SS,W,SS).swapaxes(1,2).reshape(H,W,SS*SS)
    hb=blk(hit.reshape(h,w)); cov=hb.mean(-1)
    mb=blk(np.where(hit,m,-1).reshape(h,w))
    sb=blk(np.where(hit,shade,0).reshape(h,w)); spb=blk(np.where(hit,spec,0).reshape(h,w)); db=blk(depth.reshape(h,w))
    img=np.zeros((H,W,4),np.uint8); matp=np.full((H,W),-1,int); dep=np.full((H,W),9.0)
    ramps={k:ramp(c) for k,c in pal.items()}
    names=MAT_NAMES
    for j in range(H):
        for i in range(W):
            if cov[j,i]<0.45: continue
            mm=mb[j,i][mb[j,i]>=0]; mat=np.bincount(mm).argmax()
            sel=mb[j,i]==mat; s=sb[j,i][sel].mean(); sp=spb[j,i][sel].max()
            R=ramps[names[mat]]
            f=np.clip(s*4.0-0.4,0,4); lo=int(np.floor(f)); bay=((0,2),(3,1))[j%2][i%2]/4+0.125
            fr=f-lo
            idx=min(4,lo+(1 if (fr>0.62 or (abs(fr-0.5)<0.12 and bay>0.5)) else 0))
            if sp>0.55 and names[mat] in ("armour","trim","metal"): idx=4
            col=R[idx]
            if names[mat]=="eye": col=R[3]
            img[j,i,:3]=col; img[j,i,3]=255; matp[j,i]=mat; dep[j,i]=db[j,i][sel].mean()
    names_=names
    for j in range(1,H):
        for i in range(W):
            if matp[j,i]==2 and matp[j-1,i]!=2 and (i+1<W and matp[j,i+1]==2) and (i>0 and matp[j,i-1]==2):
                img[j,i,:3]=(255,240,220)
                break
    # inner lines: a pixel noticeably farther than its upper/left neighbour, or across armour/eye, gets one tone darker
    out=img.copy()
    for j in range(H):
        for i in range(W):
            if matp[j,i]<0: continue
            for dj,di in ((-1,0),(0,-1),(1,0),(0,1)):
                jj,ii=j+dj,i+di
                if 0<=jj<H and 0<=ii<W and matp[jj,ii]>=0 and dep[j,i]-dep[jj,ii]>0.09:
                    R=ramps[names[matp[j,i]]]; out[j,i,:3]=R[0]; break
    # outline (sel-out): transparent pixels next to the sprite take the darkest tone of the neighbour's material
    for j in range(H):
        for i in range(W):
            if matp[j,i]>=0: continue
            for dj,di in ((0,1),(0,-1),(1,0),(-1,0)):
                jj,ii=j+dj,i+di
                if 0<=jj<H and 0<=ii<W and matp[jj,ii]>=0:
                    out[j,i,:3]=(14,12,12); out[j,i,3]=255; break
    return Image.fromarray(out,'RGBA')
def pal(armour, trim, eye, second=(0xC8,0x1E,0x1E)):
    return {"armour":armour,"trim":trim,"eye":eye,"grille":(0x50,0x50,0x54),"metal":(0x9A,0x9E,0xA4),"dark":(0x36,0x36,0x3A),"second":second}
def E(rows): return np.array([[1 if c=="#" else 2 if c=="r" else 0 for c in r] for r in rows])
EMB={   # 13 x 9, simplified (not the official artwork)
 "arch":   E(["....#####....","...##...##...","..##.....##..","..#.......#..","..#.......#..","..##.....##..","...#.....#...",".####...####.","............."]),
 "wdrop":  E(["......r......","......r......","#....rrr....#","##...rrr...##",".###rrrrr###.","..##rrrrr##..","...#.rrr.#...",".....###.....","....#####...."]),
 "wsword": E(["......#......","#.....#.....#","##....#....##",".###.###.###.","..#########..","...##.#.##...","......#......","......#......",".....###....."]),
 "wolf":   E(["..#.......#..","..##.....##..","..#########..",".###########.",".##.#####.##.",".###########.","..#########..","...##rrr##...","....#####...."]),
 "rfist":  E(["....rrrrr....","...rrrrrrr...","...rrrrrrr...","...rrrrrrr...","....rrrrrr...","....rrrrr....",".....rrr.....","....#####....","...#.....#..."]),
 "bolt":   E([".......rrr...","......rrr....",".....rrr.....","....rrrrrr...","......rrr....",".....rrr.....","....rrr......","...rr........","..r.........."]),
 "raven":  E(["#...........#","##.........##","###...#...###",".####.#.####.","..#########..","...#######...",".....###.....",".....#.#.....","............."]),
 "drake":  E([".....###.....","....#####....","...##r#r##...","...#######...","....#####....","...##.#.##...","..##..#..##..","......#......",".....#.#....."]),
 "inq":    E(["..#########..","......#......","....#####....","...##r#r##...","...#######...","....##.##....","......#......","......#......","..#########.."]),
 "gaunt":  E(["...#.#.#.#...","...#.#.#.#...","...#######...","...#######...","...#######...","....######...","....#####....","....#####....","...#######..."]),
}
CH={"ULTRAMARINES":  (pal((0x24,0x4E,0xB8),(0xF0,0xEC,0xE0),(0xFF,0x30,0x28)),"arch"),
    "BLOOD ANGELS":  (pal((0xB8,0x14,0x14),(0xE8,0xC0,0x58),(0x60,0xFF,0x70),(0x70,0x08,0x08)),"wdrop"),
    "DARK ANGELS":   (pal((0x16,0x4E,0x28),(0xE4,0xD4,0xA8),(0xFF,0x30,0x28)),"wsword"),
    "IMPERIAL FISTS":(pal((0xF0,0xC4,0x1C),(0x20,0x20,0x20),(0xFF,0x30,0x28),(0xC8,0x1E,0x1E)),"rfist"),
    "SPACE WOLVES":  (pal((0x7C,0x96,0xA8),(0x24,0x24,0x28),(0xFF,0xD0,0x30),(0xC8,0x1E,0x1E)),"wolf"),
    "WHITE SCARS":   (pal((0xE8,0xE4,0xD8),(0xE0,0x24,0x1C),(0xFF,0x30,0x28),(0xD0,0x1C,0x16)),"bolt"),
    "RAVEN GUARD":   (pal((0x2A,0x2A,0x2E),(0xEC,0xEC,0xEC),(0xFF,0x30,0x28)),"raven"),
    "SALAMANDERS":   (pal((0x22,0x8C,0x2E),(0x24,0x24,0x24),(0xFF,0x80,0x20),(0xF0,0x90,0x20)),"drake"),
    "IRON HANDS":    (pal((0x2C,0x2C,0x30),(0xC8,0xCC,0xD0),(0xFF,0x30,0x28)),"gaunt"),
    "DEATHWATCH":    (pal((0x26,0x26,0x2A),(0xC8,0xCC,0xD4),(0xFF,0x2C,0x24),(0xC8,0x1E,0x1E)),"inq"),
}

W_, H_ = 64, 74
FRAMES = 16
CHAPTERS = ["ULTRAMARINES", "BLOOD ANGELS", "DARK ANGELS", "IMPERIAL FISTS", "WHITE SCARS", "DEATHWATCH"]   # theme 0..5 of fit3/fw/face.c
DEVICE_DIR = "/nand/system/image/"


def name(theme, i): return "dw_h%d%02d.bin" % (theme, i)


def encode(img):
    """an RGBA sprite -> an LVGL image file on black (cf 4, RGB565 little endian)"""
    a = np.asarray(img.convert("RGBA"), np.float32); rgb = a[..., :3] * (a[..., 3:4] / 255.0)
    px = (rgb[..., 0].astype(np.uint16) >> 3) << 11 | (rgb[..., 1].astype(np.uint16) >> 2) << 5 | (rgb[..., 2].astype(np.uint16) >> 3)
    return struct.pack("<I", 4 | W_ << 10 | H_ << 21) + px.astype("<u2").tobytes()


def sprite(theme, i):
    p, em = CH[CHAPTERS[theme]]
    return render(2 * math.pi * i / FRAMES, p, W=W_, H=H_, SS=6, emblem=EMB[em])


def _one(ti): return name(*ti), encode(sprite(*ti))


def generate(cache=None):
    """{file name: bytes} of every frame of every chapter. With `cache` (a directory), the frames are kept there under the hash of this script and reused."""
    import hashlib
    key = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()[:16]
    names = [name(t, i) for t in range(len(CHAPTERS)) for i in range(FRAMES)]
    if cache:
        d = os.path.join(cache, "helmet-" + key)
        if all(os.path.isfile(os.path.join(d, n)) for n in names): return {n: open(os.path.join(d, n), "rb").read() for n in names}
    from multiprocessing import Pool
    with Pool() as pool: out = dict(pool.map(_one, [(t, i) for t in range(len(CHAPTERS)) for i in range(FRAMES)]))
    if cache:
        os.makedirs(d, exist_ok=True)
        for n, b in out.items(): open(os.path.join(d, n), "wb").write(b)
    return out


def main(argv):
    if not argv: print(__doc__); return 2
    os.makedirs(argv[0], exist_ok=True)
    for n, b in sorted(generate().items()): open(os.path.join(argv[0], n), "wb").write(b)
    print("%d frames" % (len(CHAPTERS) * FRAMES)); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
