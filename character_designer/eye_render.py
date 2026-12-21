"""Original, deterministic Qt illustration for the character eye designer."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
    QRadialGradient,
)

_W, _H = 680, 400
_INK = "#303048"


def _point(x, y):
    return QPointF(float(x), float(y))


def _line(p, points, color, width):
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(QPolygonF([_point(*xy) for xy in points]))


def _fill(p, path, fill, border=None, width=1.0):
    p.setPen(Qt.PenStyle.NoPen if border is None else QPen(QColor(border), width))
    p.setBrush(fill if not isinstance(fill, str) else QColor(fill))
    p.drawPath(path)


def _ellipse(p, x, y, rx, ry, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color if not isinstance(color, str) else QColor(color))
    p.drawEllipse(QRectF(x-rx, y-ry, 2*rx, 2*ry))


def _path(start, *segments, closed=False):
    path = QPainterPath(_point(*start))
    for segment in segments:
        if len(segment) == 2:
            path.lineTo(_point(*segment))
        else:
            path.cubicTo(*[_point(segment[n], segment[n+1]) for n in (0, 2, 4)])
    if closed:
        path.closeSubpath()
    return path


def _poly(points):
    return _path(points[0], *points[1:], closed=True)


def _star(cx, cy, radius, inner, arms, start=-math.pi/2):
    return _poly([(cx + r*math.cos(start + a*math.pi/arms),
                   cy + r*math.sin(start + a*math.pi/arms))
                  for a in range(arms*2) for r in (radius if a%2 == 0 else inner,)])


def _tint(base, factor, alpha=255):
    c = QColor(base)
    c = c.lighter(factor) if factor >= 100 else c.darker(round(10000/factor))
    c.setAlpha(alpha)
    return c


def _ring(p, x, y, radius, color, width):
    p.setPen(QPen(QColor(color), width))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(_point(x, y), radius, radius)


def _texture(p, kind, x, y, r, base):
    pale, dark = _tint(base, 170, 190), _tint(base, 44, 170)
    if kind == "radial":
        for i in range(34):
            angle = 2*math.pi*i/34
            vals = (r*(.45 + .1*math.sin(i*3)), r*(.88+.06*(i%2)))
            coords = [(x+d*math.cos(angle), y+d*math.sin(angle)) for d in vals]
            _line(p, coords, dark if i%3 == 0 else pale, .9)
    elif kind == "double_ring":
        _ring(p, x, y, .67*r, pale, 2.1)
        _ring(p, x, y, .82*r, dark, 1.7)
    elif kind == "halo":
        _ring(p, x, y, .68*r, pale, 5.1)
        _ring(p, x, y, .73*r, "#f5dbb4", .8)
    elif kind == "starburst":
        _fill(p, _star(x,y,r*.89,r*.52,12), pale)
        _fill(p, _star(x,y,r*.70,r*.44,12), dark)
    elif kind == "freckles":
        for i in range(21):
            a = i*2.3999632
            d = r*(.47+.37*((i*7)%19)/19)
            _ellipse(p, x+d*math.cos(a),y+d*math.sin(a),.9+i%3*.47,.8+i%3*.38,
                     pale if i%4 else dark)
    elif kind == "petals":
        for i in range(8):
            a=i*math.pi/4
            p.save()
            p.translate(x,y)
            p.rotate(math.degrees(a))
            _fill(p, _path((0,-.32*r),(-.19*r,-.53*r,-.14*r,-.81*r,0,-.89*r),
                           (.14*r,-.81*r,.19*r,-.53*r,0,-.32*r),closed=True), pale)
            p.restore()
    elif kind == "chevrons":
        for i in range(10):
            p.save()
            p.translate(x,y)
            p.rotate(i*36)
            _line(p,[(-.12*r,-.78*r),(0,-.63*r),(.12*r,-.78*r)],pale,1.6)
            p.restore()
    elif kind == "marble":
        for i in range(-4,5):
            b = i*r*.25
            path = _path((x-r,y+b),(x-r*.55,y+b-r*.64,x+r*.28,y+b+r*.54,x+r,y+b-r*.30))
            p.setPen(QPen(pale if i%2 else dark, 1.4 + abs(i)%2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
    elif kind == "spiral":
        for j in range(3):
            pts=[]
            for n in range(40):
                a=n*math.pi/33 + j*2*math.pi/3
                d=r*(.32+n*.015)
                pts.append((x+d*math.cos(a),y+d*math.sin(a)))
            _line(p,pts,pale,1.8)
    elif kind == "diamond":
        for d,c in ((r*.91,pale),(r*.68,dark)):
            _fill(p,_poly([(x,y-d),(x+d,y),(x,y+d),(x-d,y)]),Qt.BrushStyle.NoBrush,c,1.4)
        for a in (0,math.pi*.5,math.pi,math.pi*1.5):
            _ellipse(p,x+.84*r*math.cos(a),y+.84*r*math.sin(a),1.5,1.5,pale)
    elif kind == "crescent_flecks":
        for i in range(6):
            p.save()
            p.translate(x,y)
            p.rotate(i*60)
            d=.73*r
            _fill(p, _path((-3,-d-3),(-8,-d,-4,-d+7,3,-d+4),
                           (0,-d+3,-1,-d,-3,-d-3),closed=True),pale)
            p.restore()


def _pupil(p, kind, x, y, r, base):
    ink = _tint(base, 18)
    if kind in ("round","oval","slit","horizontal"):
        sx, sy = {"round":(.37,.37),"oval":(.31,.49),"slit":(.11,.58),
                  "horizontal":(.59,.18)}[kind]
        _ellipse(p,x,y,r*sx,r*sy,ink)
    elif kind == "diamond":
        _fill(p,_poly([(x,y-r*.54),(x+r*.29,y),(x,y+r*.54),(x-r*.29,y)]),ink)
    elif kind == "star":
        _fill(p,_star(x,y,r*.52,r*.28,5),ink)
    elif kind == "heart":
        t=r*.48
        _fill(p,_path((x,y+t),(x-t*2,y-t*.27,x-t*.80,y-t*1.36,x,y-t*.46),
                      (x+t*.80,y-t*1.36,x+t*2,y-t*.27,x,y+t),closed=True),ink)


def _highlights(p, kind, x, y, r):
    warm, soft = "#fff9e9", QColor(216, 235, 255, 210)
    x, y = x-r*.32, y-r*.25  # Screen-light direction is identical in both eyes.
    if kind in ("single","double"):
        _ellipse(p,x,y,.19*r,.15*r,warm)
        if kind == "double":
            _ellipse(p,x+.60*r,y+.67*r,.09*r,.07*r,soft)
    elif kind == "catchlight":
        for i in range(2):
            for j in range(2):
                px,py=x+i*r*.135,y+j*r*.157
                _fill(p,_poly([(px,py),(px+r*.102,py-r*.035),
                               (px+r*.125,py+r*.08),(px+r*.02,py+r*.113)]),warm)
    elif kind == "crescent":
        k=r*.37
        _fill(p,_path((x-k,y),(x-k*.45,y-k*1.15,x+k*.75,y-k*.93,x+k,y),
                      (x+k*.55,y-k*.52,x-k*.32,y-k*.33,x-k,y),closed=True),warm)
    elif kind == "sparkle":
        _fill(p,_star(x,y,r*.24,r*.07,4),warm)
        _ellipse(p,x+.62*r,y+.58*r,r*.07,r*.07,soft)


def _draw_eye(p, cx, cy, spec, mirrored):
    shape=spec["shape"]
    base=QColor(spec["color"])

    def point(x, y):
        return cx+(x-.5)*(-132 if mirrored else 132), cy+(y-.5)*78

    def controls(values):
        return tuple(t for i in range(0,8,2) for t in point(values[i],values[i+1]))

    upper,lower=(controls(shape[key]) for key in ("upper", "lower"))
    outline=_path(upper[:2],upper[2:],lower[2:],closed=True)
    white=QLinearGradient(_point(cx,cy-28),_point(cx,cy+33))
    white.setColorAt(0,QColor("#c1bacc"))
    white.setColorAt(.65,QColor("#fff9f1"))
    white.setColorAt(1,QColor("#ece4e1"))
    _fill(p,outline,white)
    p.save()
    p.setClipPath(outline)
    r=33
    cy2=cy+2
    iris=QRadialGradient(_point(cx,cy2),r,_point(cx,cy2+10))
    iris.setColorAt(0,_tint(base,110))
    iris.setColorAt(.62,_tint(base,142))
    iris.setColorAt(.90,_tint(base,92))
    iris.setColorAt(1,_tint(base,43))
    _ellipse(p,cx,cy2,r,r,iris)
    p.save()
    round_clip=QPainterPath()
    round_clip.addEllipse(_point(cx,cy2),r-1,r-1)
    p.setClipPath(round_clip,Qt.ClipOperation.IntersectClip)
    _texture(p,spec["pattern"],cx,cy2,r,base)
    _pupil(p,spec["pupil"],cx,cy2,r,base)
    p.restore()
    shade=QLinearGradient(_point(cx,cy-35),_point(cx,cy+15))
    shade.setColorAt(0,QColor(38,30,69,170))
    shade.setColorAt(1,QColor(38,30,69,0))
    _fill(p,outline,shade)
    _highlights(p,spec["highlight"],cx,cy2,r)
    p.restore()
    _fill(p,outline,Qt.BrushStyle.NoBrush,"#794e6d",1.3)
    lid=_path(upper[:2],upper[2:])
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(_INK),4.5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    p.drawPath(lid)
    ox,oy=upper[:2]
    sign=1 if mirrored else -1
    _line(p,[(ox-sign*10,oy-4),(ox+sign*4,oy-5),(ox+sign*10,oy-11)],_INK,2.8)


def _face(p):
    for side in (-1,1):
        cx=340+side*142
        _ellipse(p,cx,212,19,36,"#c58d98")
        _ellipse(p,cx+side*5,212,12,27,"#e5a9a3")
    face=_path((340,69),(248,69,196,132,196,205),(196,281,251,337,310,360),
               (330,369,350,369,370,360),(429,337,484,281,484,205),
               (484,132,432,69,340,69),closed=True)
    tint=QLinearGradient(_point(340,68),_point(340,369))
    for at,color in ((0,"#e6b6b6"),(.40,"#fff0dc"),(.72,"#f4cbb6"),(1,"#e5a7a3")):
        tint.setColorAt(at,QColor(color))
    _fill(p,face,tint,"#9a657c",2)
    for side in (-1,1):
        center=340+side*104
        grad=QRadialGradient(_point(center,263),36)
        grad.setColorAt(0,QColor(222,113,125,88))
        grad.setColorAt(1,QColor(222,113,125,0))
        _ellipse(p,center,263,43,26,grad)
    _line(p,[(333,249),(326,269),(335,274),(342,272)],"#c17f81",1.9)
    _line(p,[(318,301),(332,305),(340,304),(348,305),(363,301)],"#a96373",2.2)
    _line(p,[(332,310),(342,312),(351,310)],"#d68f91",1.7)
    hair=_path((190,170),(178,110,220,65,269,53),(309,33,378,30,425,55),
               (475,74,505,126,489,172),(464,153,438,118,417,101),
               (401,124,378,136,357,143),(371,118,376,111,375,95),
               (341,128,296,148,263,150),(272,135,280,121,285,105),
               (246,129,229,152,190,170),closed=True)
    fill=QLinearGradient(_point(200,55),_point(445,168))
    for at,color in ((0,"#685375"),(.58,"#544968"),(1,"#383650")):
        fill.setColorAt(at,QColor(color))
    _fill(p,hair,fill,"#3f354d",2)
    for line in ([(217,113),(250,81),(288,64),(317,59)],[(346,59),(393,64),(429,80),(452,109)]):
        _line(p,line,"#8f7593",2)
    _line(p,[(220,177),(245,166),(270,165),(292,172)],"#785469",3)
    _line(p,[(388,172),(410,165),(435,166),(460,177)],"#785469",3)


def render_eyes(left, right, *, size=(680,400)):
    """Return a neutral face preview; left and right are the viewer's sides."""
    w,h=map(int,size)
    if not (1 <= w <= 4096 and 1 <= h <= 4096):
        raise ValueError("eye preview size must be between 1 and 4096 pixels per dimension")
    image=QImage(w,h,QImage.Format.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise MemoryError("could not allocate eye preview")
    image.fill(QColor("#f2ecfa"))
    p=QPainter(image)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale=min(w/_W,h/_H)
        p.translate((w-_W*scale)/2,(h-_H*scale)/2)
        p.scale(scale,scale)
        _ellipse(p,340,206,182,178,"#e8dfee")
        _face(p)
        _draw_eye(p,263,208,left,False)
        _draw_eye(p,417,208,right,True)
    finally:
        p.end()
    return image
