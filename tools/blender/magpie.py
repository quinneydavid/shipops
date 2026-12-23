"""Magpie. A salvaged home PC and external radiator on a Spindle linkage.

Run in Blender 4.5. Add --still path.png to render the assembled machine.
"""
from math import cos, pi, sin
from pathlib import Path
from runpy import run_path
import sys


def desktop(main, lod, pivot, box, pipe, mesh, surface, oxide, alloy, nickel, braid, copper):
    pcb = surface("Solder mask", (.014,.14,.067), .18, .43)
    plastic = surface("Reclaimed ABS", (.68,.64,.53), .1, .57)
    blade = surface("Fan blades", (.115,.128,.14), .23, .42)
    wire = surface("12V insulation", (.85,.43,.023), .06, .55)
    strap = surface("Tie down webbing", (.122,.109,.065), .03, .85)
    rotors = []
    harness = pivot("Harness", (0,0,0), main)
    fin = surface("Stamped aluminium", (.31,.374,.396), .83,.37)
    tube = surface("Braided coolant hose", (.023,.029,.035), .25,.52)
    ceramic = surface("Fan bearing", (.46,.479,.45), .44,.3)
    cable_tie = surface("Cable tie", (.041,.047,.05), .08,.66)
    gasket = surface("Gasket", (.017,.012,.009), .08,.84)

    def cable(mat, r, *path):
        from mathutils import Vector

        points = list(map(Vector,path))
        count = 5 if lod else 8
        normal = Vector((0,0,1))
        verts, faces = [], []
        for i,point in enumerate(points):
            tangent = (points[min(len(points)-1,i+1)]-points[max(i-1,0)]).normalized()
            normal = (normal-tangent*normal.dot(tangent)).normalized()
            binormal = tangent.cross(normal)
            for u in range(count):
                angle = u*2*pi/count
                verts.append(tuple(point+r*(cos(angle)*normal+sin(angle)*binormal)))
                if i:
                    j = (i-1)*count+u
                    k = (i-1)*count+(u+1)%count
                    faces.append((j,k,k+count,j+count))
        mesh(harness,mat,verts,faces)

    def fan(name, parent, pos, radius, color):
        # Thin scooped blades in a dark recess. The hub moves with the rotor.
        rotor = pivot(name, pos, parent)
        # The centre GPU rotor reverses. Distinct whole revolutions keep
        # the bearings in phase across each one-second NLA loop.
        rotor["turns"] = {"CPUFan": 1, "PSUFan": -1, "GraphicsFan1": -2,
                          "GraphicsFan2": 3, "Extractor": 1}.get(name,2)
        rotors.append(rotor)
        if lod == 2:
            # TV keeps actual spinning blades. A single recessed six-sided
            # inlet frees the budget otherwise spent on hidden cylinders.
            x,y,z = pos
            mesh(parent,braid,[(x+radius*cos(i*pi/3), y+radius*sin(i*pi/3),
                                z-.005) for i in range(6)], [tuple(range(6))])
            for j in range(4):
                angle = j*pi/2
                profile = [(0,0), (.923,-.075), (.95,.566), (.397,.768)]
                points = [(r*radius*cos(angle+a),r*radius*sin(angle+a),.004) for r,a in profile]
                mesh(rotor,ceramic if j == 0 else color,points,[(0,1,2,3)])
            return
        pipe(braid, (pos[0],pos[1],pos[2]-.022), (pos[0],pos[1],pos[2]-.006), radius, parent)
        pipe(color, (0,0,-.003), (0,0,.014), radius*.31, rotor)
        n = (11 if name == "Extractor" else 9) if not lod else 6
        for j in range(n):
            angle = j*2*pi/n
            profile = [(.26,-.12),(.89,.07),(.96,.47),(.57,.5),(.28,.24)]
            verts = [(radius*r*cos(angle+a),radius*r*sin(angle+a),z+.016*a)
                     for z in (0,.006) for r,a in profile]
            mesh(rotor,fin if j == 0 else color,verts,[(4,3,2,1,0),(5,6,7,8,9)]
                 + [(i,(i+1)%5,(i+1)%5+5,i+5) for i in range(5)])
        pipe(nickel,(0,0,.014),(0,0,.017),radius*.115,rotor)
        if not lod:
            # An off-centre balancing weight makes the blades readable in motion.
            box(ceramic,(radius*.211,0,.016),(radius*.106,radius*.218,.005),rotor)

    # A single computer radiator scavenged with the case. The desktop
    # mounting holes do not match the chassis, so two slotted rails carry
    # its weight on the back crossmember, clear of the rear-leg bearings.
    cooler = pivot("Radiator",(.002,.747,.852),main)
    cooler.rotation_euler.x = pi/2
    box(oxide,(0,0,-.019),(.467,.516,.071),cooler)
    for x in (-.205,.205):
        box(alloy,(x,.739,.414),(.043,.056,.575),harness)
    fan("Extractor",cooler,(0,0,.054),.202,fin)
    if lod < 2:
        box(braid,(0,0,.018),(.435,.423,.013),cooler)
        # Stamped channels are visible through the fan and at the sides.
        for j in range(27 if not lod else 11):
            x = -.207+j*.414/(26 if not lod else 10)
            box(fin,(x,0,.031),(.006,.421,.013),cooler)
        for s in (-1,1):
            box(alloy,(0,s*.234,.011),(.474,.049,.113),cooler)
            box(nickel,(s*.222,0,.04),(.014,.424,.082),cooler)
            box(braid,(s*.211,0,.061),(.016,.427,.047),cooler)
            for t in (-1,1):
                x,y = s*.189,t*.19
                box(oxide,(x,y,.059),(.048,.05,.046),cooler)
                pipe(nickel,(x,y,.079),(x,y,.089),.016,cooler)
                if not lod:
                    box(braid,(x,y,.09),(.018,.004,.003),cooler)
            for z in (.284,.492,.64):
                pipe(nickel,(s*.207,.706,z),(s*.207,.741,z),.014,harness)
            # Lower mounting shoe tied to an unpainted channel.
            box(oxide,(s*.191,.713,.187),(.091,.123,.069),harness)
            box(alloy,(s*.205,.731,.225),(.062,.087,.023),harness)
        # Reused coolant lines bend around the ATX power supply. The hose
        # and return terminate in compression fittings at the CPU block.
        box(copper,(-.24,-.045,.351),(.065,.123,.054),harness)
        for i in range(2):
            x = -.316-i*.068
            y = -.073+i*.064
            path = [(-.244,y,.342), (x,y,.448), (x-.023,.021,.606),
                    (x-.013,.217,.682+i*.043), (x,.561,.692+i*.055),
                    (x+.018,.697,.678+i*.046), (-.272,.747,.657+i*.065)]
            cable(tube,.023,*path)
            pipe(copper,(-.24,y,.341),(x,y,.454),.028,harness)
            pipe(nickel,(-.271,.747,.657+i*.065),(-.219,.747,.657+i*.065),.034,harness)
            pipe(gasket,(-.283,.747,.657+i*.065),(-.268,.747,.657+i*.065),.028,harness)
            if not lod:
                for j in range(3):
                    yy=.32+.019*j
                    pipe(alloy,(x-.01,yy,.685+i*.048),(x-.01,yy+.007,.685+i*.048),.031,harness)
        if not lod:
            # One improvised wire finger guard. The diagonal braces pass
            # above the swept blades, leaving the intake unobstructed.
            for s in (-1,1):
                pipe(nickel,(-.191,s*.191,.096),(.191,-s*.191,.096),.006,cooler)
            for r in (.118,.183):
                for j in range(16):
                    a,b = j*pi/8,(j+1)*pi/8
                    pipe(alloy,(r*cos(a),r*sin(a),.101),(r*cos(b),r*sin(b),.101),.0035,cooler)
            for j in range(9):
                box(oxide,(-.184+.044*j,.236,.071),(.021,.012,.01),cooler)
            for i in range(2):
                x=.197+i*.011
                cable(wire if i else braid,.006,(x,.666,.671),(x,.599,.544),
                      (.143,.516,.442),(.085,.574,.252),(-.114,.651,.259))
            box(cable_tie,(.196,.626,.601),(.05,.025,.018),harness)
    # A cut-down office tower tray, 305 x 244 mm ATX board, uncovered sockets.
    box(alloy,(-.11,-.11,.185),(.602,1.09,.075))
    box(pcb,(-.145,-.252,.241),(.47,.587,.021))
    box(oxide,(-.152,-.21,.287),(.27,.268,.072))
    if lod < 2:
        for i in range((11,5)[lod]):
            x = -.27+i*.235/(10 if not lod else 4)
            box(nickel,(x,-.21,.367),(.009,.247,.114))
        for i in range(2):
            box(pcb,(-.349+i*.04,-.289,.339),(.014,.322,.173))
            for j in range(6 if not lod else 2):
                box(braid,(-.338+i*.04,-.415+j*.049,.365),(.009,.034,.068))
        for j in range(4):
            box(nickel,(-.295+j*.091,-.543,.284),(.072,.064,.06))
            box(braid,(-.295+j*.091,-.577,.284),(.057,.006,.037))
        for x in (-.31,-.22,-.16):
            pipe(alloy,(x,-.014,.248),(x,-.014,.316),.022)
    if not lod:
        for j in range(3):
            x = -.207+j*.096
            box(braid,(x,-.421,.262),(.066,.059,.024),harness)
            for i in range(7):
                for side in (-1,1):
                    box(nickel,(x+.037*side,-.445+i*.008,.257),(.013,.004,.008),harness)
            box(copper,(x,-.47,.253),(.076,.003,.003),harness)
    # Faded plastic from the host beige PC remains on its mismatched CPU cooler.
    box(plastic,(-.151,-.21,.43),(.251,.251,.032))
    fan("CPUFan",main,(-.151,-.21,.466),.118,plastic)
    # ATX PSU with an exposed connector bank and a thin wire guard.
    box(oxide,(-.17,.51,.315),(.318,.302,.303))
    box(alloy,(-.17,.51,.47),(.32,.303,.017))
    fan("PSUFan",main,(-.17,.51,.504),.135,blade)
    if lod < 2:
        for i in range(7):
            pipe(nickel,(-.3,.397+i*.037,.533),(-.039,.397+i*.037,.533),.004)
        for i in range(3):
            box(braid,(-.28+i*.082,.352,.318),(.061,.02,.049))
    # A 340 mm triple-fan gaming card, tilted to clear the actuator.
    card = pivot("GraphicsCard",(.247,.065,.546),main)
    card.rotation_euler.y = .91
    box(pcb,(0,0,-.061),(.252,.655,.015),card)
    box(alloy,(0,0,-.021),(.236,.644,.064),card)
    box(oxide,(0,0,.017),(.252,.654,.027),card)
    box(nickel,(0,-.331,0),(.267,.012,.147),card)
    for i in range(3):
        fan("GraphicsFan"+str(i),card,(0,(i-1)*.209,.051),.098,blade)
    if lod < 2:
        for x in (-.115,.115):
            box(nickel,(x,0,.037),(.012,.61,.016),card)
            pipe(copper,(x*1.09,-.289,-.036),(x*1.09,.292,-.036),.009,card)
        for j in range(3):
            box(braid,(-.078+j*.078,-.339,-.032),(.057,.011,.028),card)
        for j in range((23,8)[lod]):
            box(nickel,(0,-.3+j*.6/(22 if not lod else 7),-.019),(.252,.008,.052),card)
    for y in (-.253,.378):
        box(alloy,(.222,y,.328),(.055,.034,.379))
        if lod < 2:
            box(strap,(0,y-.065,.154),(.901,.046,.027))
    # Uneven seat-belt straps cinch the salvaged tray to the chassis.
    for y,z in ((.095,.29),(.603,.556)):
        box(strap,(-.162,y,z),(.551,.046,.025))
        for x in (-.426,.104):
            box(strap,(x,y,(z+.105)/2),(.024,.046,z-.1))
        box(nickel,(-.368,y,z+.017),(.067,.057,.018))
    if lod < 2:
        for i in range(5 if not lod else 2):
            x = -.282+i*.028
            cable(wire if i%2 else braid,.012,(x,.35,.31),(x,.22,.49),
                  (x+.031,.054,.511),(x+.044,.011,.283))
        for i in range(4 if not lod else 2):
            y = .27+i*.028
            cable(wire if i in (0,3) else braid,.013,(-.042,.382,.29),
                  (.014,.438,.566),(.089,y+.096,.772),(.17,y,.713),(.181,y,.61))
        cable(braid,.021,(-.374,-.013,.252),(-.472,.161,.35),(-.397,.32,.414),(-.244,.34,.345))
        # A PCIe riser lets the card sit on its own bracket. No case or side panel.
        for i in range(6):
            y = -.226+.027*i
            cable(braid,.014,(.071,y,.25),(.115,y,.328),(.245,y,.306),(.314,y,.408))
        # Reuse the original consumer light pipe, with a single surviving segment.
        led = surface("Remnant light pipe", (.28,.029,.8), .1,.2,1.6)
        box(led,(.126,.096,.026),(.008,.327,.011),card)
    if not lod:
        # Wire ties rather than a chassis. Wrap behind the card between the fan intakes.
        for y in (-.105,.105):
            for x in (-.135,.135):
                box(braid,(x,y,0),(.009,.014,.166),card)
            for z in (-.079,.079):
                box(braid,(0,y,z),(.275,.014,.009),card)
            box(braid,(-.132,y,.088),(.04,.025,.03),card)
            pipe(braid,(-.132,y,.095),(-.188,y-.018,.14 if y<0 else .114),.006,card)
        # One loop of slack and a cable that used to feed a drive bay.
        cable(braid,.016,(.04,.154,.254),(.36,.243,.237),(.397,.073,.246),
              (.406,-.115,.226),(.404,-.273,.242),(.361,-.316,.31),(.283,-.256,.408))
        cable(wire,.008,(.066,.08,.24),(.273,-.026,.202),(.383,.0,.22),
              (.406,.17,.209),(.38,.279,.196),(.198,.357,.261),(.058,.38,.316))
        for y in (-.274,.386):
            for z in (.212,.376):
                pipe(nickel,(.252,y,z),(.267,y,z),.017)
        for y in (-.318,.313):
            box(strap,(.386,y,.184),(.114,.044,.033))
            box(strap,(.439,y,.086),(.018,.044,.186))
            box(nickel,(.45,y,.117),(.009,.059,.045))
    return rotors


proof = None
if "--still" in sys.argv:
    index = sys.argv.index("--still")
    proof = Path(sys.argv[index+1])
    del sys.argv[index:index+2]

model = run_path(str(Path(__file__).with_name("spindle.py")), init_globals={"desktop": desktop})
if proof:
    import bpy
    from mathutils import Vector

    scene = bpy.context.scene
    for obj in model["moving"]:
        for track in obj.animation_data.nla_tracks:
            track.mute = track.name != "walk"
    scene.frame_set(6)
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0,0,-.012))
    bpy.context.object.data.materials.append(model["surface"]("Deck",(.013,.019,.026),.29,.35))
    scene.world = bpy.data.worlds.new("Cold sky")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (.158,.203,.328,1)
    focus = Vector((0,.018,.666))
    for pos,color,power,size in [((2,-1.6,3.7),(.74,.851,1),285,1.9),
                                 ((-2.5,-.41,2.7),(.369,.487,.926),231,2.3),
                                 ((-.77,2.21,2.4),(1,.635,.329),402,1.6),
                                 ((1.66,1.93,1.117),(.459,.304,.959),141,1.1)]:
        bpy.ops.object.light_add(type="AREA", location=pos)
        lamp = bpy.context.object
        lamp.rotation_euler = (focus-lamp.location).to_track_quat("-Z","Y").to_euler()
        lamp.data.color, lamp.data.energy, lamp.data.size = color,power,size
    bpy.ops.object.camera_add(location=(2.18,-1.79,2.04))
    cam = scene.camera = bpy.context.object
    cam.rotation_euler = (focus-cam.location).to_track_quat("-Z","Y").to_euler()
    cam.data.lens = 69
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 10
    scene.cycles.max_bounces = 3
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1600,1080
    scene.render.filepath = str(proof.resolve())
    bpy.ops.render.render(write_still=True)
