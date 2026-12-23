"""Outpost engineer, guard and staff officer in Blender 4.5. Metres, forward -Y, soles on Z=0."""
import argparse
from math import acos, atan2, sin, cos, pi, hypot, sqrt
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector

parser = argparse.ArgumentParser()
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--lod", type=int, choices=(0, 1, 2), default=0)
parser.add_argument("--role", choices=("engineer", "guard", "officer"))
opts = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
role = opts.role or opts.out.stem.split("-")[0]
if role not in ("engineer", "guard", "officer"):
    parser.error("Specify --role or use a guard, engineer or officer filename")
guard = role == "guard"
officer = role == "officer"
lod = opts.lod
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.fps = 24
scene.frame_end = 25
parts = {}
pivots = []
black = (.016,.019,.023)
boot = (.072,.052,.036)
iron = (.057,.066,.075)
metal = (.345,.382,.396)
orange = (.96,.216,.013)
tape = (.84,.91,.707)
lime = (.71,.89,.077)
cloth = (.113,.129,.072) if guard else (.032,.081,.118)
panel = (.184,.187,.099) if guard else (.041,.12,.163)
web = (.081,.088,.046) if guard else (.035,.042,.046)
shell = (.156,.174,.087) if guard else (.996,.501,.018)
skin = (.268,.114,.072) if guard else (.493,.259,.15)
lens = (.021,.058,.068)
team = (.038,.68,.65)
gold = (.78,.46,.07)
if officer:
    # Service dress: a tan coat and dark trousers read as staff, not infantry.
    cloth, panel, web = (.40,.29,.15), (.40,.29,.15), (.10,.055,.03)
    shell, skin = (.25,.19,.09), (.268,.114,.072)


def pivot(name, offset, parent=None):
    obj = bpy.data.objects.new(name, None)
    scene.collection.objects.link(obj)
    obj.location, obj.parent = offset, parent
    pivots.append(obj)
    return obj


def mesh(obj, color, rings, smooth=False):
    verts, polygons, colors = parts.setdefault(obj, ([], [], []))
    start = len(verts)
    n = len(rings[0])
    for ring in rings:
        verts.extend(ring)
    for i in range(len(rings)-1):
        idx = start+i*n
        for j in range(n):
            a, b = idx+j, idx+(j+1)%n
            polygons.append((a,b,b+n,a+n))
            colors.append((color, smooth))
    polygons.extend([tuple(reversed(range(start,start+n))), tuple(range(len(verts)-n,len(verts)))])
    colors.extend([(color,False)]*2)


def box(obj, color, pos, size, angle=0, axis="X"):
    w,d,h = [v*.5 for v in size]
    m = Matrix.Rotation(angle,3,axis)
    mesh(obj, color, [[Vector(pos)+m@Vector((x,y,z)) for x,y in ((-w,-d),(w,-d),(w,d),(-w,d))] for z in (-h,h)])


def loft(obj, color, rows, cx=0, n=None):
    # Each cross-section is z, half-width, front depth, back depth.
    n = n or (14,8,5)[lod]
    if lod == 2 and len(rows)>3:
        rows = [rows[0], rows[len(rows)//2], rows[-1]]
    rings = []
    for z,r,a,b in rows:
        rings.append([(cx+r*sin(2*pi*j/n), (b-a)*.5-(a+b)*.5*cos(2*pi*j/n), z) for j in range(n)])
    mesh(obj,color,rings,True)


hips = pivot("Pelvis", (0,0,.944))
torso = pivot("Chest", (0,0,.042), hips)
head = pivot("Head", (0,-.014,.556), torso)
loft(hips,cloth,[(-.094,.154,.085,.108),(-.022,.19,.113,.14),(.104,.164,.112,.113)])
loft(hips,black,[(.043,.181,.131,.137),(.103,.175,.129,.128)])
box(hips,iron,(0,-.129,.072),(.079,.023,.057))
loft(torso,cloth,[(.024,.144,.094,.094),(.183,.161,.122,.13),(.388,.206,.137,.111),
                  (.469,.227,.102,.088),(.515,.135,.065,.06)])
loft(torso,web if guard else skin,[(.47,.08,.074,.063),(.604,.069,.081,.047)])
if not officer: loft(torso,web if guard else orange,[(.1,.179,.136,.146),(.223,.18,.145,.139),
                                   (.396,.218,.157,.122),(.474,.224,.115,.098),(.493,.17,.094,.074)])
if guard:
    box(torso,panel,(0,-.139,.307),(.298,.083,.294))
    box(torso,cloth,(0,.153,.286),(.293,.134,.324))
    box(torso,team,(0,-.187,.386),(.147,.012,.032))
    if lod < 2:
        for i in range(-1,2):
            box(torso,web,(i*.086,-.195,.217),(.079,.083,.144))
            box(torso,panel,(i*.086,-.205,.27),(.081,.087,.047))
        for i in range(4):
            box(torso,web,(0,.224,.177+i*.055),(.258,.015,.019))
        box(torso,iron,(-.107,.182,.549),(.008,.008,.323))
elif officer:
    # Belted coat with a flared skirt, lapels, ribbons and shoulder boards.
    loft(torso,cloth,[(.1,.172,.128,.138),(.223,.176,.135,.134),(.396,.212,.148,.118),(.474,.224,.112,.096),(.493,.17,.092,.072)])
    loft(hips,cloth,[(-.265,.215,.168,.172),(-.1,.2,.146,.152),(.104,.176,.13,.136)])
    loft(torso,web,[(.05,.182,.138,.146),(.098,.182,.138,.146)])
    box(torso,gold,(0,-.142,.074),(.062,.014,.052))
    box(torso,(.62,.6,.5),(0,-.128,.432),(.07,.03,.12))
    box(torso,web,(0,-.146,.42),(.026,.012,.13))
    box(torso,team,(.092,-.15,.372),(.088,.012,.03))
    box(torso,(.55,.03,.02),(.092,-.15,.342),(.088,.012,.02))
    for s in (-1,1):
        box(torso,gold,(s*.176,-.006,.505),(.1,.12,.016),s*.28,"Y")
        if lod < 2:
            box(torso,shell,(s*.062,-.147,.4),(.05,.018,.15),s*.3,"Y")
            for k in range(3):
                box(torso,gold,(s*.045,-.15+.004*k,.29-.07*k),(.016,.012,.016))
else:
    for z in (.141,.253):
        a = .184 if z<.2 else .199
        loft(torso,lime,[(z-.025,a,.157,.148),(z+.025,a+.003,.161,.152)])
        if lod < 2:
            loft(torso,tape,[(z-.012,a+.005,.162,.154),(z+.012,a+.008,.164,.155)])
    box(torso,black,(0,-.163,.308),(.019,.012,.302))
for s in (-1,1):
    if lod < 2 and not officer:
        box(hips,web,(s*.145,-.087,.057),(.082,.091,.117))
        box(hips,iron,(s*.145,-.125,.076),(.08,.031,.034))
        box(torso,cloth if guard else lime,(s*.116,-.142,.386),(.063,.034,.214),-.246)
        if not guard:
            box(torso,tape,(s*.116,-.161,.385),(.034,.01,.199),-.246)
            box(torso,lime,(s*.116,.116,.379),(.062,.042,.213),.158)
        if lod == 0:
            box(torso,black,(s*.107,-.112,.476),(.063,.043,.039))
            box(torso,iron,(s*.107,-.138,.476),(.037,.008,.022))
if lod == 0 and not officer:
    box(torso,iron,(.125,-.184,.358),(.065,.043,.109))
    for j in range(4):
        box(torso,black,(.125,-.207,.345+j*.009),(.046,.008,.005))
    box(torso,team,(.125,-.207,.39),(.048,.006,.01))

# Jaw and cheekbones under wraparound eye protection. The guard wears a gaiter.
loft(head,skin,[(.003,.049,.107,-.013),(.036,.075,.115,.051),(.103,.086,.111,.081),
                (.152,.087,.093,.093),(.207,.067,.069,.071),(.227,.028,.031,.03)])
loft(head,skin,[(.066,.018,.141,-.1),(.08,.019,.146,-.09),(.121,.008,.117,-.078)],n=6)
if guard:
    loft(head,iron,[(-.028,.075,.088,.052),(.036,.085,.132,.083),(.092,.09,.148,.072)])
if not guard and lod < 2:
    box(head,(.17,.051,.039),(0,-.115,.043),(.039,.004,.005))
if officer:
    # Peaked cap: a wide crown over a dark band, a glossy visor and a badge.
    loft(head,(.05,.035,.03),[(.1,.094,.03,.09),(.16,.096,.03,.094)])
    loft(head,web,[(.158,.108,.118,.112),(.205,.11,.12,.114)])
    loft(head,shell,[(.205,.112,.122,.116),(.262,.158,.172,.146),(.284,.15,.16,.138),(.292,.07,.075,.07)])
    loft(head,black,[(.146,.1,.196,-.04),(.166,.104,.168,-.03)])
    box(head,gold,(0,-.142,.222),(.044,.03,.05))
    for s in (-1,1):
        box(head,(.03,.02,.02),(s*.036,-.106,.112),(.026,.014,.012))
for s in () if officer else (-1,1):
    box(head,lens,(s*.043,-.108,.111),(.092,.037,.056),s*.242,"Z")
    if lod < 2:
        box(head,black,(s*.044,-.107,.141),(.098,.039,.011),s*.242,"Z")
        box(head,black,(s*.088,-.027,.12),(.016,.148,.018))
        loft(head,web if guard else iron,[(.023,.026,.036,.032),(.056,.034,.052,.04),(.136,.023,.037,.025)],s*.096)
        if not lod:
            box(head,panel if guard else orange,(s*.122,-.004,.085),(.022,.061,.076))
            box(head,metal,(s*.048,-.127,.125),(.035,.003,.003),s*.242,"Z")
if not officer: loft(head,shell,[(.143,.112,.13,.117),(.177,.115,.129,.124),(.224,.097,.105,.107),
                 (.251,.061,.067,.062),(.259,.026,.03,.03)])
if not officer: loft(head,shell,[(.139,.116,.16 if guard else .19,.127),(.157,.115,.139,.125)])
if lod < 2 and not officer:
    loft(head,web if guard else tape,[(.162,.117,.135,.127),(.181,.117,.13,.124)])
    box(head,iron,(0,-.128,.192),(.085,.043,.063))
    box(head,team if guard else tape,(0,-.153,.192),(.066,.012,.034))
    if not guard:
        box(head,shell,(0,-.006,.252),(.047,.135,.022))
    if lod == 0:
        for s in (-1,1):
            box(head,web if guard else orange,(s*.098,.013,.189),(.021,.113,.026))
        box(head,black,(-.084,-.083,.057),(.013,.128,.012),-.284,"Z")
        box(head,iron,(-.06,-.144,.058),(.048,.023,.019))

limbs = []
for s,key in ((-1,"Left"),(1,"Right")):
    thigh = pivot(key+"Thigh",(s*.105,0,0),hips)
    shin = pivot(key+"Shin",(0,0,-.438),thigh)
    foot = pivot(key+"Boot",(0,0,-.425),shin)
    upper = pivot(key+"Arm",(s*.219,0,.443),torso)
    fore = pivot(key+"Forearm",(0,0,-.309),upper)
    limbs.append((s,thigh,shin,foot,upper,fore))
    if officer:
        cloth, panel = (.085,.075,.06), (.40,.29,.15)
    loft(thigh,cloth,[(-.466,.066,.066,.059),(-.34,.073,.087,.067),(-.19,.092,.093,.093),
                       (-.064,.098,.106,.124),(.021,.079,.093,.083)])
    loft(shin,cloth,[(-.381,.059,.066,.069),(-.274,.063,.061,.091),(-.149,.079,.061,.091),
                     (-.064,.069,.068,.069),(.038,.061,.064,.061)])
    loft(shin,web,[(-.114,.057,.083,-.052),(-.028,.073,.102,-.041),(.049,.044,.076,-.034)])
    loft(foot,boot,[(-.075,.07,.199,.067),(-.038,.069,.195,.069),(.009,.063,.111,.059),
                    (.103,.056,.062,.06)])
    loft(foot,black,[(-.095,.073,.201,.069),(-.069,.072,.201,.068)])
    if officer: cloth = panel
    loft(upper,cloth,[(-.336,.055,.054,.059),(-.189,.071,.071,.082),
                      (-.06,.083,.091,.087),(.022,.071,.071,.071),(.052,.045,.053,.045)])
    if not officer: loft(upper,team if guard else lime,[(-.189,.074,.074,.085),(-.153,.077,.08,.087)])
    loft(fore,panel,[(-.247,.044,.046,.047),(-.15,.051,.055,.056),
                     (-.061,.063,.067,.069),(.035,.047,.048,.049)])
    loft(fore,black,[(-.379,.031,.045,.039),(-.327,.05,.066,.05),(-.276,.045,.055,.054),(-.222,.04,.043,.04)])
    if lod < 2 and not officer:
        box(thigh,panel,(s*.078,0,-.22),(.054,.142,.159))
        box(thigh,web,(s*.081,0,-.176),(.057,.148,.051))
        loft(shin,black,[(-.095,.075,.07,.08),(-.072,.074,.073,.079)])
        loft(foot,web,[(.046,.065,.078,.069),(.106,.063,.07,.068)])
        box(fore,web,(-s*.034,-.04,-.299),(.039,.039,.066))
        loft(fore,web,[(-.241,.048,.053,.051),(-.2,.05,.055,.051)])
        if not lod:
            for j in range(4):
                box(foot,black,(0,-.097+.011*j,.002+j*.014),(.075,.01,.01))
                box(fore,iron,(s*.041,-.039+j*.023,-.326),(.015,.018,.052))
            box(upper,panel,(s*.063,0,-.09),(.048,.109,.094))
            box(upper,team,(s*.088,0,-.072),(.009,.064,.02))
            box(shin,panel,(0,-.093,-.027),(.092,.026,.088))
            loft(foot,iron,[(-.066,.063,.202,-.135),(-.041,.064,.202,-.142),(-.022,.041,.176,-.132)])
            for k in range(3):
                z = -.185-k*.042
                loft(shin,panel,[(z-.017,.066,.064,.095),(z,.071,.068,.099),(z+.012,.062,.062,.088)])
            for i in range(3):
                box(thigh,web,(s*.108,-.011,-.213-i*.019),(.009,.097,.008))

# The wrist carries a compact carbine or cordless driver. Align its axis to local -Z.
tool = pivot("Tool",(0,0,-.324),limbs[1][-1])
if officer:
    # The dispatch case hangs from the free hand. Its base is .37 m below the grip.
    red = (.52,.028,.018)
    box(tool,black,(0,0,-.012),(.03,.15,.026))
    for s in (-1,1):
        box(tool,black,(0,s*.066,-.035),(.026,.02,.05))
    box(tool,red,(0,0,-.215),(.125,.46,.31))
    box(tool,(.86,.83,.72),(0,0,-.2),(.131,.466,.07))
    if lod < 2:
        for s in (-1,1):
            box(tool,gold,(0,s*.14,-.075),(.135,.045,.05))
            for z in (-.075,-.355):
                box(tool,black,(0,s*.215,z),(.133,.05,.05))
else:
    box(tool,iron,(0,0,0),(.046,.173,.051))
if guard:
    box(tool,black,(0,-.097,-.023),(.068,.087,.379))
    box(tool,panel,(0,-.097,-.219),(.056,.083,.139))
    box(tool,iron,(0,-.096,-.308),(.032,.032,.143))
    box(tool,iron,(0,-.097,.199),(.052,.126,.073))
    box(tool,web,(0,.002,-.116),(.05,.159,.071),.11)
    if lod < 2:
        box(tool,black,(0,-.154,-.051),(.046,.051,.091))
        box(tool,lens,(0,-.154,-.099),(.038,.038,.011))
        box(tool,iron,(0,-.099,-.37),(.047,.047,.063))
        if not lod:
            for j in range(7):
                box(tool,black,(0,-.135,-.159-j*.019),(.061,.012,.009))
elif not officer:
    box(tool,orange,(0,-.095,-.012),(.082,.078,.163))
    box(tool,iron,(0,-.094,-.112),(.055,.049,.062))
    box(tool,metal,(0,-.094,-.164),(.015,.012,.067))
    box(tool,black,(0,.074,0),(.082,.061,.106))

mat = bpy.data.materials.new("Service kit")
mat.use_nodes = True
nodes = mat.node_tree.nodes
bsdf = nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = .69
vc = nodes.new("ShaderNodeVertexColor")
vc.layer_name = "Color"
mat.node_tree.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
for parent,(verts, faces, colors) in parts.items():
    data = bpy.data.meshes.new(parent.name)
    data.from_pydata(verts,[],faces)
    data.materials.append(mat)
    paint = data.color_attributes.new(name="Color", type="FLOAT_COLOR", domain="CORNER")
    for f,(rgb,smooth) in zip(data.polygons,colors):
        f.use_smooth = smooth
        for k in f.loop_indices:
            paint.data[k].color = (*rgb,1)
    obj = bpy.data.objects.new(parent.name+"Kit",data)
    scene.collection.objects.link(obj)
    obj.parent = parent
    if not lod:
        bevel = obj.modifiers.new("Seams","BEVEL")
        bevel.width, bevel.segments, bevel.harden_normals = .003, 1, True
        bevel.limit_method = "ANGLE"
        bevel.angle_limit = 1.19
        obj.modifiers.new("Broad faces","WEIGHTED_NORMAL")

def ease(frame, begin, end):
    x = min(1, max(0, (frame-begin)/(end-begin)))
    return x*x*(3-2*x)


def reach_left(target, pole, weight, limb=0):
    # Two-link inverse kinematics in chest space. The elbow stays on the
    # outside of the torso as the hand follows the earpiece or console lever.
    arm, fore = limbs[limb][-2:]
    span = target - arm.location
    axis = span.normalized()
    distance = min(.629, span.length)
    along = (.309**2 - .321**2 + distance**2)/(2*distance)
    axis_out = (pole - axis*pole.dot(axis)).normalized()
    elbow = along*axis + sqrt(.309**2-along**2)*axis_out
    wrist = (distance*axis - elbow).normalized()
    z = -elbow.normalized()
    x = z.cross(wrist).normalized()
    aim = Matrix((x, z.cross(x), z)).transposed().to_quaternion()
    arm.rotation_euler = arm.rotation_euler.to_quaternion().slerp(aim, weight).to_euler()
    flex = -acos(min(1, -z.dot(wrist)))
    fore.rotation_euler = (-.24 + (flex+.24)*weight, -.11*(1-weight), 0)


def gesture(action, frame):
    # The right hand carries the driver. Keep it pointed away from the head
    # and reserve the unencumbered left hand for all three service gestures.
    right, driver = limbs[1][-2:]
    left, palm = limbs[0][-2:]
    if action == "set":
        # Swing the case up over the table edge, lower it and let go.
        hold = ease(frame, 0, 15) - ease(frame, 23, 36)
        lower = ease(frame, 12, 19)
        torso.rotation_euler = (.02+.2*hold, 0, -.1*hold)
        head.rotation_euler = (.2*hold, 0, .08*hold)
        grip = Vector((.24, -.56, 1.24-.1*lower))
        target = torso.rotation_euler.to_matrix().transposed() @ (grip-hips.location-torso.location)
        reach_left(target, Vector((.9, .5, -.7)), hold, 1)
    elif action == "watch":
        # Check the time, then look up and across the apron for an answer.
        look = ease(frame, 0, 12) - ease(frame, 40, 54)
        scan = ease(frame, 48, 62) - ease(frame, 82, 95)
        head.rotation_euler = (.34*look-.05*scan, 0, .16*look+.62*scan*cos(pi*(frame-55)/27))
        torso.rotation_euler.z = .12*look
        reach_left(Vector((.05, -.33, .3)), Vector((.95, -.1, -.6)), look, 1)
    elif action == "salute":
        raised = ease(frame, 0, 9) - ease(frame, 33, 43)
        brow = head.location + Vector((-.13, -.12, .13))
        reach_left(brow, Vector((-1, .12, -.1)), raised)
    elif action == "radio":
        listen = ease(frame, 0, 14) - ease(frame, 70, 84)
        scan = .44*ease(frame, 16, 30) - .87*ease(frame, 34, 54) + .43*ease(frame, 58, 70)
        torso.rotation_euler.z = .48*scan
        head.rotation_euler = (.09*listen, -.088*listen, scan)
        right.rotation_euler.y -= .134*listen
        driver.rotation_euler.x += .218*listen
        ear = head.location + head.rotation_euler.to_matrix() @ Vector((-.173, -.007, .079))
        reach_left(ear, Vector((-.96, -.93, -.42)), listen)
    elif action == "signal":
        lift = ease(frame, 0, 10) - ease(frame, 50, 60)
        # Two broad sweeps. Lead from the shoulder and let the forearm lag.
        sweep = .5 - .5*cos(2*pi*(max(10, min(frame, 50))-10)/20)
        follow = .5 - .5*cos(2*pi*(max(12, min(frame, 52))-12)/20)
        torso.rotation_euler.y = (-.08+.164*sweep)*lift
        head.rotation_euler = (-.223*lift, -.45*torso.rotation_euler.y, -.19*lift)
        left.rotation_euler = (.08-.281*lift, .13+(1.72+1.03*sweep)*lift, .194*lift)
        palm.rotation_euler = (-.24+.292*lift, -.11+(.48+.62*follow)*lift, 0)
        right.rotation_euler.y -= .648*lift
        driver.rotation_euler.x += .206*lift
    elif action == "reset":
        hold = ease(frame, 0, 16) - ease(frame, 40, 54)
        pull = ease(frame, 18, 36)
        look = ease(frame, 41, 53) - ease(frame, 60, 72)
        torso.rotation_euler = (.02+(.182+.131*pull)*hold+.113*look, 0, .076*hold+.165*look)
        head.rotation_euler = (.092*hold+.268*pull*hold+.127*look, 0, -.179*hold+.315*look)
        right.rotation_euler.y -= .209*hold
        driver.rotation_euler.x += .211*hold
        # Fixed pivot in metres. A short pull brings the grip towards the
        # operator before they release it and turn to the readout on the right.
        angle = .185 + 1.875*pull
        grip = Vector((-.209, -.64+.263*sin(angle), 1.17+.263*cos(angle)))
        target = torso.rotation_euler.to_matrix().transposed() @ (grip-hips.location-torso.location)
        reach_left(target, Vector((-.84, .38, -1.16)), hold)


# Keep the original eight actions and the guard unchanged. Export gestures
# first to preserve the original neutral transforms used by the other clips.
service = {"set": 36, "watch": 96, "salute": 44} if officer else {} if guard else {"radio": 84, "signal": 60, "reset": 72}
scene.frame_end = max(service.values(), default=24) + 1
scene.frame_start = 0 if service else 1
# Solve two-link leg angles from a planted ankle path. Idle hands hold the tool
# at low ready. Keep each action in place so the game owns travel and steering.
for action in (*service,"idle","walk",*(() if officer else ("work","carry","attack","hit","celebrate","retreat"))):
    duration = service.get(action, 24)
    for frame in range(1,duration+2,2):
        t = (frame-1)/duration
        pulse = sin(pi*t)**4
        travel = action in ("walk","carry","retreat")
        walk = -1 if action=="retreat" else 1
        height = .93-.025*cos(4*pi*t) if travel else .944+.004*sin(2*pi*t)
        height += {"work":-.122,"hit":-.17,"celebrate":.011}.get(action,0)*pulse
        if action == "reset":
            height -= .087*(ease(frame-1, 15, 37)-ease(frame-1, 41, 56))
        if action == "signal":
            height -= .027*sin(pi*t)**2*(.5+.5*cos((frame-11)*pi/10))
        hips.location.z=height
        hips.keyframe_insert(data_path="location",frame=frame)
        lean = {"work":.46,"hit":-.37,"attack":.09,"carry":.16}.get(action,0)
        torso.rotation_euler = ((.105 if travel else .02)+lean*pulse,0,.073*sin(2*pi*t) if travel else 0)
        head.rotation_euler = (-torso.rotation_euler.x*.48,0,.13*sin(2*pi*t) if action=="idle" else 0)
        for s,leg,knee,foot,arm,fore in limbs:
            phase = (t+(.5 if s>0 else 0))%1
            reach = .214*(4*abs(phase-.5)-1)*walk if travel else .039*s
            drop = height-.095-(.112*max(0,sin(2*pi*phase)) if travel else 0)
            bend = acos(min(1,(reach**2+drop**2-.438**2-.425**2)/(2*.438*.425)))
            pitch = atan2(reach,drop)-atan2(.425*sin(bend),.438+.425*cos(bend))
            leg.rotation_euler.x = pitch
            knee.rotation_euler.x = bend
            foot.rotation_euler.x = -pitch-bend
            swing = -.26*cos(2*pi*phase)*walk if travel else 0
            upper = .08+swing
            lower = -.63 if s>0 else -.24
            spread = -.13*s
            if action=="celebrate":
                spread -= s*2.3*pulse
            if action=="hit":
                upper += .61*pulse
            if action=="carry":
                upper, lower = -.38,-1.07
            if action in ("work","attack"):
                upper = -.42-.34*pulse
                lower = -.73-.14*pulse
                if action=="attack":
                    upper, lower = -.91+.137*pulse,-.75
                if s<0:
                    spread=.12
            if guard and action == "attack":
                # Align the grip and supporting palm to the same recoiling rail.
                dx = .056-s*.219
                reach = (.435 if s>0 else .549)-.025*pulse
                drop = .162 if s>0 else .121
                span = hypot(dx,reach)
                lower = -acos(min(1,(span**2+drop**2-.309**2-.324**2)/(2*.309*.324)))
                upper = -atan2(span,drop)-atan2(.324*sin(lower),.309+.324*cos(lower))
                arm.rotation_euler = (upper,0,atan2(dx,reach))
                fore.rotation_euler = (lower,0,0)
            else:
                if officer and s > 0:
                    # A loaded hand barely swings, and hangs clear of the coat.
                    upper, lower, spread = .02+swing*.35, -.08, -.17
                arm.rotation_euler = (upper, spread, 0)
                fore.rotation_euler = (lower, .11*s, 0)
        if action in service:
            gesture(action, frame-1)
        tool.rotation_euler = (.045*sin(t*4*pi) if action=="work" else 0,0,0)
        if guard and action == "attack":
            aim = Matrix.Rotation(-pi/2-torso.rotation_euler.x-.06*pulse,3,"X")
            tool.rotation_euler = (fore.rotation_euler.to_matrix().transposed() @
                                   arm.rotation_euler.to_matrix().transposed() @ aim).to_euler()
        if officer:
            # The case hangs plumb whatever the arm does.
            rig = torso.rotation_euler.to_matrix() @ limbs[1][-2].rotation_euler.to_matrix() @ limbs[1][-1].rotation_euler.to_matrix()
            tool.rotation_euler = rig.transposed().to_euler()
        for obj in (torso,head,tool,*[o for _,*group in limbs for o in group]):
            obj.keyframe_insert(data_path="rotation_euler",frame=frame)
    for obj in pivots:
        anim = obj.animation_data
        clip = anim.action
        anim.action = None
        track = anim.nla_tracks.new()
        track.name = action
        track.strips.new(action, 0 if action in service else 1, clip)
        track.mute = True
scene.frame_set(1)
opts.out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(opts.out.resolve()),export_format="GLB",export_yup=True,
                          export_animation_mode="NLA_TRACKS",export_apply=True,export_force_sampling=True)
