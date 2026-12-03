"""Generate a small campus survey GLB from the checked-in WGS84-aligned data.

Use Python 3 for a dependency-free export or run with Blender --background
--python tools/build-survey-model.py to additionally save an editable .blend.
"""
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "assets/survey.json").read_text())
POLYGONS = {key: [tuple(point) for point in value] for key, value in DATA["polygonsXZ"].items()}

COLORS = {
    "grass": "#718759", "rubber": "#aa655e", "court": "#945d5a",
    "key": "#577f9e", "line": "#eae5d4", "steel": "#759399",
    "white": "#e4e4da", "plinth": "#a49d90", "roof": "#adaca2",
    "glass": "#749095", "window-frame": "#d6d5ca", "yellow": "#dfb744",
    "blue": "#3e6585", "red": "#a45d4b", "backboard": "#dedbc9",
    "rim": "#b95e43", "solar": "#293544", "solar-frame": "#777f83",
    "screen": "#343f47", "screen-blue": "#465969", "screen-warm": "#5e5b54",
    "padded-blue": "#466899", "stone": "#817e71", "recess": "#41484a",
    "plaque": "#817057", "stage-tile": "#b4786b",
    "stage-roof": "#625b59", "stage-edge": "#ddd3c5",
}
groups = {}
active = None


def group(name):
    global active
    active = groups.setdefault(name, defaultdict(list))


def quad(material, a, b, c, d):
    active[material].extend(((a, b, c), (a, c, d)))


def roof_quad(material, a, b, c, d):
    points = [(x,z) for x,_,z in (a,b,c)]
    if cross(*points) > 0:
        quad(material,d,c,b,a)
    else:
        quad(material,a,b,c,d)


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def upward(point, height):
    return point[0], height, point[1]


def surface(material, polygon, height, *, underside=False):
    # All exported ground polygons have simple outlines. An ear-clipped cap
    # handles recessed corners without filling their exterior.
    points = list(polygon)
    area = sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))
    if area > 0:
        points.reverse()
    while len(points) > 3:
        for i, b in enumerate(points):
            a, c = points[i - 1], points[(i + 1) % len(points)]
            if cross(a, b, c) >= -1e-7:
                continue
            occupied = any(
                all(turn <= 1e-7 for turn in (cross(a, b, p), cross(b, c, p), cross(c, a, p)))
                for p in points if p not in (a, b, c)
            )
            if not occupied:
                face = (c,b,a) if underside else (a,b,c)
                active[material].append(tuple(upward(p, height) for p in face))
                points.pop(i)
                break
        else:
            raise ValueError(f"Cannot triangulate {polygon!r}")
    face = points[::-1] if underside else points
    active[material].append(tuple(upward(p, height) for p in face))


def lerp(a, b, factor):
    return a[0] + (b[0] - a[0]) * factor, a[1] + (b[1] - a[1]) * factor


def aligned_track_edges(outer, inner):
    # Include each surveyed corner and intersect both outlines on the same
    # rays so the ring and lane markings meet through the curved ends.
    ox, oz = -5.7, 16.2
    angles = sorted({math.atan2(z-oz,x-ox) for x,z in outer+inner})

    def sample(polygon, angle):
        rx, rz = math.cos(angle), math.sin(angle)
        for (ax,az),(bx,bz) in zip(polygon,polygon[1:]+polygon[:1]):
            dx,dz = bx-ax,bz-az
            det = rx*dz-rz*dx
            if abs(det) < 1e-9:
                continue
            px,pz = ax-ox,az-oz
            distance = (px*dz-pz*dx)/det
            fraction = (px*rz-pz*rx)/det
            if distance > 0 and -1e-7 <= fraction <= 1+1e-7:
                return ox+distance*rx,oz+distance*rz
        raise ValueError("Track section does not cross the survey ring")

    return ([sample(outer,angle) for angle in angles],
            [sample(inner,angle) for angle in angles])


def ribbon(material, points, height, width, closed=False):
    end = points[1:] + points[:1] if closed else points[1:]
    for a, b in zip(points, end):
        length = math.dist(a, b)
        if length < 1e-6:
            continue
        dx, dz = (b[1] - a[1]) * width / (2 * length), (a[0] - b[0]) * width / (2 * length)
        quad(material, (a[0]+dx, height, a[1]+dz), (a[0]-dx, height, a[1]-dz),
             (b[0]-dx, height, b[1]-dz), (b[0]+dx, height, b[1]+dz))


def box(material, center, width, height, depth):
    x, y, z = center
    a, b = x - width / 2, x + width / 2
    c, d = y - height / 2, y + height / 2
    e, f = z - depth / 2, z + depth / 2
    quad(material, (a,d,e), (a,d,f), (b,d,f), (b,d,e))
    quad(material, (a,c,e), (b,c,e), (b,c,f), (a,c,f))
    quad(material, (a,c,e), (a,d,e), (b,d,e), (b,c,e))
    quad(material, (b,c,f), (b,d,f), (a,d,f), (a,c,f))
    quad(material, (a,c,f), (a,d,f), (a,d,e), (a,c,e))
    quad(material, (b,c,e), (b,d,e), (b,d,f), (b,c,f))


def sides(material, polygon, bottom, top):
    area = sum(cross((0, 0), a, b) for a, b in zip(polygon, polygon[1:] + polygon[:1]))
    ring = polygon if area > 0 else polygon[::-1]
    for a, b in zip(ring, ring[1:] + ring[:1]):
        quad(material, upward(a, bottom), upward(a, top), upward(b, top), upward(b, bottom))


def court(polygon, height, equipment_height, extension):
    a, b, c, d = polygon

    def p(u, v):
        return lerp(lerp(a, b, u), lerp(d, c, u), v)

    def arc(u, v, ru, rv, start, end):
        return [p(u+ru*math.cos(start + (end-start)*i/24),
                  v+rv*math.sin(start + (end-start)*i/24)) for i in range(25)]

    surface("court", polygon, height)
    for v1, v2 in ((.012, .218), (.782, .988)):
        surface("key", [p(.334,v1),p(.666,v1),p(.666,v2),p(.334,v2)], height + .035)
    surface("key", arc(.5,.5,.113,.06,0,math.tau)[:-1], height + .035)
    line_height = height + .075
    ribbon("line", [p(.012,.012),p(.988,.012),p(.988,.988),p(.012,.988)], line_height, .07, True)
    ribbon("line", [p(.012,.5),p(.988,.5)], line_height, .07)
    ribbon("line", arc(.5,.5,.113,.06,0,math.tau), line_height,.07)
    for flip in (False, True):
        def edge(v):
            return 1-v if flip else v

        ribbon("line", [p(.334,edge(.012)),p(.334,edge(.218)),
                        p(.666,edge(.218)),p(.666,edge(.012))], line_height,.07)
        ribbon("line", arc(.5,edge(.218),.119,.066,math.pi if flip else 0,
                           math.tau if flip else math.pi), line_height,.07)
        start = math.pi + .3 if flip else .3
        end = math.tau - .3 if flip else math.pi - .3
        ribbon("line", arc(.5,edge(.05),.447,.226,start,end), line_height,.07)
        x, z = p(.5, edge(-extension))
        bx, bz = p(.5, edge(.027))
        box("steel", (x,height+equipment_height*.53,z), .11,equipment_height*1.06,.11)
        box("steel", ((x+bx)/2,height+equipment_height*1.01,(z+bz)/2),
            .12,.13,abs(bz-z)+.12)
        box("backboard", (bx,height+equipment_height*1.05,bz), 1.66,.91,.09)
        ring = p(.5,edge(.052))
        ribbon("rim", [(ring[0]+.225*math.cos(i*math.tau/24),ring[1]+.225*math.sin(i*math.tau/24))
                       for i in range(24)], height+equipment_height*.93,.04,True)


def athletics():
    group("操場、跑道與球架")
    outer, inner = aligned_track_edges(POLYGONS["track-outer"], POLYGONS["track-inner"])
    for i in range(len(outer)):
        j = (i + 1) % len(outer)
        roof_quad("rubber", upward(outer[i],.085), upward(outer[j],.085),
                  upward(inner[j],.085), upward(inner[i],.085))
    surface("rubber", POLYGONS["track-straight"], .14)
    surface("grass", POLYGONS["track-inner"], .085)
    for lane in range(7):
        edge = [lerp(a,b,lane/6) for a,b in zip(outer,inner)]
        ribbon("line", edge, .122, .065, True)

    a, b, c, d = POLYGONS["track-straight"]
    for lane in range(7):
        u = lane / 6
        ribbon("line", [lerp(a,d,u),lerp(b,c,u)], .19,.065)
    for key in DATA["infieldCourts"]:
        court(POLYGONS[key], .135, 3.3, .042)


def canopy():
    group("半戶外球場")
    a,b,c,d = polygon = POLYGONS["covered-court"]
    playing = [lerp(point, tuple(sum(q[i] for q in polygon)/4 for i in (0,1)), .075)
               for point in (a,d,c,b)]
    surface("plinth", polygon, .08)
    court(playing, .14, 3.2, .05)
    for side in ((a,b), (d,c)):
        for k in range(5):
            x,z = lerp(*side, k/4)
            box("steel", (x,3.84,z), .19,7.5,.19)
            box("padded-blue", (x,.79,z), .31,1.39,.31)
    roof_quad("white", upward(a,7.75),upward(b,7.75),upward(c,7.7),upward(d,7.7))
    surface("white", polygon, 7.62, underside=True)
    screen_colors = ("screen", "screen-blue", "screen", "screen-warm", "screen")
    for left, right in ((a,b),(b,c),(c,d),(d,a)):
        count = round(math.dist(left,right)/.34)
        facade_run(left,right,False,"screen",3.20,3.30)
        facade_run(left,right,False,"screen",7.60,7.75)
        for i in range(count):
            facade_run(left,right,False,screen_colors[i%len(screen_colors)],3.29,7.63,
                       (i+.19)/count,(i+.78)/count)


def facade_run(a, b, inward, material, y1, y2, start=0, stop=1):
    left, right = lerp(a,b,start), lerp(a,b,stop)
    q, r = upward(left,y1), upward(left,y2)
    s, t = upward(right,y2), upward(right,y1)
    if inward:
        quad(material,t,s,r,q)
    else:
        quad(material,q,r,s,t)


def gym():
    group("體育館")
    a,b,c,d = polygon = POLYGONS["gym"]
    height = 12.25
    sides("white",polygon,.10,height)
    surface("white",polygon,height)

    def roof_point(u,v,lift=.16):
        return upward(lerp(lerp(a,b,u),lerp(d,c,u),v),height+lift)

    for band in (.11,.57):
        for row in range(4):
            z0,z1 = band+.076*row,band+.076*(row+.89)
            for column in range(25):
                x0,x1 = .07+.0344*column,.07+.0344*(column+.91)
                quad("solar",roof_point(x0,z0),roof_point(x0,z1),
                     roof_point(x1,z1),roof_point(x1,z0))

    # The public hall photograph shows the stone end wall, light pilasters,
    # recess and plaque. The south elevation is visible in the 2023 deck.
    def offset(left,right,distance):
        extent = math.dist(left,right)
        dx,dz = (right[1]-left[1])*distance/extent,(left[0]-right[0])*distance/extent
        return (left[0]+dx,left[1]+dz),(right[0]+dx,right[1]+dz)

    left,right = offset(b,c,.07)
    for p,q in ((0,.31),(.70,1)):
        facade_run(left,right,False,"stone",.14,height,p,q)
        for row in range(1,10):
            projected_left,projected_right = offset(left,right,.035)
            y = row*1.23
            facade_run(projected_left,projected_right,False,"plinth",y,y+.035,p,q)
    left,right = offset(b,c,.16)
    for p,q in ((.275,.32),(.69,.735)):
        facade_run(left,right,False,"white",.16,13.22,p,q)
    facade_run(left,right,False,"plaque",9.67,12.25,.35,.66)
    facade_run(left,right,False,"recess",.12,3.11,.36,.65)
    facade_run(left,right,False,"window-frame",4.12,5.73,.36,.65)
    left,right = offset(b,c,.23)
    for k in range(4):
        start = .372+k*.068
        facade_run(left,right,False,"recess",4.23,5.6,start,start+.058)
    left,right = offset(c,d,.12)
    for k in range(12):
        start = (k+.14)/12
        facade_run(left,right,False,"glass",7.42,8.78,start,start+.61/12)
    for k in range(9):
        start = k/9
        facade_run(left,right,False,"plinth",7.19,height+.33,start,start+.028)


def science():
    # The 2023 school photograph verifies the four floor bands, yellow
    # parapets, blue/red accents and the pale gable on the street elevation.
    group("科學館")
    a,b,c,d,e,f = polygon = POLYGONS["science"]
    height = 12.6
    sides("white",polygon,.10,height)
    surface("roof",polygon,height+.005)
    surface("plinth",polygon,.49)
    for left,right in zip(polygon,polygon[1:]+polygon[:1]):
        extent = math.dist(left,right)
        dx,dz = (right[1]-left[1])*.026/extent, (left[0]-right[0])*.026/extent
        a1,b1 = (left[0]+dx,left[1]+dz),(right[0]+dx,right[1]+dz)
        a2,b2 = (a1[0]+dx,a1[1]+dz),(b1[0]+dx,b1[1]+dz)
        bays = max(1, round(extent/2.42))
        for floor in range(4):
            base = .7+floor*2.96
            if floor:
                facade_run(a1,b1,False,"yellow",base+.02,base+.43,.018,.982)
            for bay in range(bays):
                p,q = (bay+.10)/bays,(bay+.91)/bays
                facade_run(a1,b1,False,"window-frame",base+.58,base+2.56,p,q)
                facade_run(a2,b2,False,"glass",base+.70,base+2.45,p+.025/bays,q-.025/bays)
                mid = (p+q)/2
                a3,b3 = (a2[0]+dx,a2[1]+dz),(b2[0]+dx,b2[1]+dz)
                facade_run(a3,b3,False,"window-frame",base+.70,base+2.45,mid-.025/bays,mid+.025/bays)
                if floor and bay % 4 == 0:
                    facade_run(a2,b2,False,"blue" if bay % 8 == 0 else "red",
                               base+.02,base+.43,p,p+.17/bays)
    west,east = lerp(a,f,.5),lerp(b,c,.5)
    ridge = height+1.34
    for left, right in ((a,b),(f,c)):
        roof_quad("roof",upward(left,height),upward(right,height),upward(east,ridge),upward(west,ridge))

        def panel_point(u,v,lift=.17):
            x,z = lerp(lerp(left,right,u),lerp(west,east,u),v)
            return x,height+(ridge-height)*v+lift,z

        for column in range(16):
            u,v = .16+.61*column/16,.16+.61*(column+.91)/16
            for row in range(3):
                p,q = .39+row*.14,.39+(row+.88)*.14
                roof_quad("solar",panel_point(u,p),panel_point(v,p),
                          panel_point(v,q),panel_point(u,q))
    for left,top,right in ((a,west,f),(b,east,c)):
        active["white"].append((upward(left,height),upward(top,ridge),upward(right,height)))


def platform():
    group("司令台")
    roof = POLYGONS["platform"]
    footprint = [
        (-17.7, -31.9), (-3.2, -32.1), (-2.2, -18.7),
        (-4.2, -17.55), (-7.0, -16.95), (-10.1, -16.73),
        (-13.2, -16.98), (-16.0, -17.65), (-17.2, -18.6),
    ]
    sides("stage-tile", footprint, .06, 1.08)
    sides("stage-edge", footprint, 1.08, 1.32)
    surface("stage-edge", footprint, 1.32)
    sides("stage-edge", roof, 5.34, 5.72)
    surface("stage-roof", roof, 5.72)
    surface("stage-edge", roof, 5.34, underside=True)

    # Three cream downstand beams run between the rear wall and canopy edge.
    for x, front in ((-14.5, -16.4), (-10.3, -15.45), (-6.1, -15.45)):
        length = front + 32.6
        box("stage-edge", (x, 5.20, front-length/2), .39, .31, length)
    box("white", (-10.4, 3.32, -32.0), 14.35, 4.0, .41)
    for x in (-17.25, -3.4):
        box("stage-tile", (x, 1.69, -29.5), .71, 1.28, .72)
        box("white", (x, 3.89, -29.5), .71, 3.14, .72)


def external_buildings():
    # Only the three-storey exterior volumes and their visible roof colors
    # are documented. Detailed wall finishes and fenestration remain open.
    for key, roof_color in (("kindergarten", "roof"), ("annex", "steel")):
        name = DATA["nearbyBuildings"][key]["name"]
        group(name)
        polygon = POLYGONS[key]
        height = DATA["nearbyBuildings"][key]["estimatedHeight"]
        sides("white", polygon, 0, height)
        surface(roof_color, polygon, height)


def linear(value):
    return value / 12.92 if value < .04045 else ((value+.055)/1.055)**2.4


def rgb(name):
    return tuple(int(COLORS[name][i:i+2],16) for i in (1,3,5))


def write_glb():
    binary = bytearray()
    views, accessors, meshes, nodes = [], [], [], []
    materials = [
        {"name": name, "doubleSided": True, "pbrMetallicRoughness": {
            "baseColorFactor": [*[linear(value/255) for value in rgb(name)], 1],
            "metallicFactor": 0, "roughnessFactor": .86}}
        for name in COLORS
    ]
    names = list(COLORS)
    for label, geometries in groups.items():
        primitives = []
        for material, triangles in geometries.items():
            points = [point for triangle in triangles for point in triangle]
            accessor = len(accessors)
            accessors.append({"bufferView":accessor,"componentType":5126,"count":len(points),"type":"VEC3",
                              "min":[min(axis) for axis in zip(*points)],"max":[max(axis) for axis in zip(*points)]})
            views.append({"buffer":0,"byteOffset":len(binary),"byteLength":len(points)*12,"target":34962})
            for point in points:
                binary.extend(struct.pack("<fff",*point))
            primitives.append({"attributes":{"POSITION":accessor},"material":names.index(material)})
        nodes.append({"name":label,"mesh":len(meshes)})
        meshes.append({"name":label,"primitives":primitives})
    document = {"asset":{"version":"2.0","generator":"Taoyuan campus survey exporter"},
                "scene":0,"scenes":[{"nodes":list(range(len(nodes)))}],"nodes":nodes,
                "meshes":meshes,"materials":materials,"accessors":accessors,"bufferViews":views,
                "buffers":[{"byteLength":len(binary)}]}
    header = json.dumps(document,ensure_ascii=False,separators=(",",":")).encode()
    header += b" " * (-len(header)%4)
    output = struct.pack("<4sII",b"glTF",2,28+len(header)+len(binary))
    output += struct.pack("<I4s",len(header),b"JSON")+header
    output += struct.pack("<I4s",len(binary),b"BIN\x00")+binary
    (ROOT/"assets/survey.glb.gz").write_bytes(gzip.compress(output,compresslevel=9,mtime=0))


def save_blender():
    try:
        import bpy
    except ModuleNotFoundError:
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for name, geometry in groups.items():
        points, faces, mapping = [], [], []
        for color, triangles in geometry.items():
            for triangle in triangles:
                faces.append(tuple(range(len(points),len(points)+3)))
                points.extend((x,-z,y) for x,y,z in triangle)
                mapping.append(color)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(points,[],faces)
        mesh.update()
        obj = bpy.data.objects.new(name,mesh)
        bpy.context.scene.collection.objects.link(obj)
        for color in geometry:
            material = bpy.data.materials.get(color) or bpy.data.materials.new(color)
            material.diffuse_color = (*(linear(c/255) for c in rgb(color)),1)
            mesh.materials.append(material)
        IDs = {color:i for i,color in enumerate(geometry)}
        for face,color in zip(mesh.polygons,mapping):
            face.material_index = IDs[color]
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT.parent/"taoyuan-survey.blend"))


athletics()
canopy()
gym()
science()
platform()
external_buildings()
write_glb()
save_blender()
