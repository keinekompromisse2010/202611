"""
TouchDesigner native particle system builder
=============================================

Ports the interactive particle "projector content" (originally built as
particle_projector.html) into a native TouchDesigner network: GPU instancing
via a Geometry COMP driven by a Script CHOP, with the same controls
(count / speed / color / size / shape) and the same interaction sources
(mouse, webcam motion detection, Hokuyo LiDAR via the existing
hokuyo_bridge.py WebSocket bridge).

HOW TO RUN
----------
1. Open TouchDesigner (tested conceptually against the stable 2023/2025.x
   Python API; parameter names below are taken from the current official
   docs at docs.derivative.ca, but I have not been able to run this inside
   TouchDesigner myself, so a couple of names may need a small correction
   on first run -- see the NOTE comments below for the spots I'm least
   certain about).
2. Open the Textport (Dialogs > Textport and DATs, or Alt+T).
3. Run:
       exec(open(r"/Users/someyakei/td_particle_build.py").read())
   (adjust the path if you copied the file elsewhere, e.g. onto the
   Windows machine's own drive).
4. A new component named "particleSystem1" appears at the root of the
   current network (wherever your Textport's home network is, usually
   /project1). Dive into it to see the full node tree, or just select it
   and open its parameter page ("Particles" / "Interaction" tabs) -- those
   mirror the HTML version's control panel.
5. Point window1 (inside particleSystem1) at your projector's monitor:
   select it, set its "Monitor" parameter to the projector's display index,
   and turn "Fullscreen" on.
6. For LiDAR: run hokuyo_bridge.py exactly as before (it already speaks
   plain WebSocket+JSON, which TD's native WebSocket DAT can read
   directly -- no changes needed to that script). Set the Lidarhost /
   Lidarport custom parameters on particleSystem1 to match, then enable
   "Lidarenabled".
7. For the camera: pick the device directly on the videodevicein1 TOP's
   own "Device" parameter (native per-camera selection in TD), then turn
   "Cameraenabled" on on particleSystem1.

WHAT TO CHECK IF SOMETHING DOESN'T WORK ON FIRST RUN
-----------------------------------------------------
I don't have a TouchDesigner instance to test this script against, so it
was written strictly from the current official documentation. The spots
with a "NOTE:" comment are the ones most likely to need a one-line fix if
your TD build's parameter names differ slightly (e.g. a renamed par on
Feedback TOP or WebSocket DAT). If you hit an error, paste it back and it
can be fixed immediately -- these are usually one-line corrections.
"""

import math

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

DEST = parent() if parent() is not None else op('/')  # parent() is None when run via exec() in the Textport
NAME = 'particleSystem1'

existing = DEST.op(NAME)
if existing:
    existing.destroy()

comp = DEST.create(baseCOMP, NAME)
comp.nodeX, comp.nodeY = 0, 0


def mk(parentComp, optype, name, x=0, y=0):
    n = parentComp.create(optype, name)
    n.nodeX, n.nodeY = x, y
    return n


# ---------------------------------------------------------------------------
# Custom parameters on particleSystem1 (the control panel)
# ---------------------------------------------------------------------------

pageP = comp.appendCustomPage('Particles')

p = pageP.appendInt('Count', label='量 Count')[0]
p.default, p.normMin, p.normMax, p.min, p.max, p.clampMin, p.clampMax = 300, 10, 2000, 1, 20000, True, True
p.val = 300

p = pageP.appendFloat('Speed', label='速度 Speed')[0]
p.default, p.normMin, p.normMax = 1.0, 0.0, 5.0
p.val = 1.0

p = pageP.appendFloat('Size', label='大きさ Size')[0]
p.default, p.normMin, p.normMax = 4.0, 0.5, 30.0
p.val = 4.0

p = pageP.appendFloat('Sizevar', label='大きさのばらつき Size variance')[0]
p.default, p.normMin, p.normMax = 0.5, 0.0, 1.0
p.val = 0.5

p = pageP.appendMenu('Shape', label='形 Shape')[0]
p.menuNames = ['circle', 'square', 'triangle', 'star', 'image']
p.menuLabels = ['Circle', 'Square', 'Triangle', 'Star', 'Image']
p.default = 'circle'
p.val = 'circle'

p = pageP.appendFile('Imagefile', label='画像パーティクル Custom image')[0]
p.default = ''
p.val = ''

p = pageP.appendMenu('Colormode', label='色モード Color mode')[0]
p.menuNames = ['rainbow', 'single', 'gradient', 'white']
p.menuLabels = ['レインボー', '単色', 'グラデーション', '白']
p.default = 'rainbow'
p.val = 'rainbow'

rgb = pageP.appendRGB('Singlecolor', label='色 Color')
rgb[0].default, rgb[1].default, rgb[2].default = 0.44, 0.76, 1.0
for c in rgb:
    c.val = c.default

rgb = pageP.appendRGB('Gradcolor1', label='グラデーション色1')
rgb[0].default, rgb[1].default, rgb[2].default = 1.0, 0.24, 0.67
for c in rgb:
    c.val = c.default

rgb = pageP.appendRGB('Gradcolor2', label='グラデーション色2')
rgb[0].default, rgb[1].default, rgb[2].default = 0.17, 0.53, 0.77
for c in rgb:
    c.val = c.default

p = pageP.appendMenu('Motion', label='動きの種類 Motion')[0]
p.menuNames = ['drift', 'rise', 'fall', 'swirl', 'burst', 'flock']
p.menuLabels = ['ドリフト', '上昇', '降下', '渦巻き', '放射', '群れ Flock']
p.default = 'drift'
p.val = 'drift'

# "flock" motion: boids-style separation/alignment/cohesion, for a
# teamLab-ish school-of-fish / flock-of-birds look. Tunable so the overall
# feel can go from a tight school to a loose, drifting swarm.
p = pageP.appendFloat('Flockradius', label='群れ 近傍半径 Flock neighbor radius')[0]
p.default, p.normMin, p.normMax = 0.25, 0.05, 1.0
p.val = 0.25

p = pageP.appendFloat('Flockseparation', label='群れ 分離 Separation')[0]
p.default, p.normMin, p.normMax = 1.0, 0.0, 3.0
p.val = 1.0

p = pageP.appendFloat('Flockalignment', label='群れ 整列 Alignment')[0]
p.default, p.normMin, p.normMax = 1.0, 0.0, 3.0
p.val = 1.0

p = pageP.appendFloat('Flockcohesion', label='群れ 結合 Cohesion')[0]
p.default, p.normMin, p.normMax = 1.0, 0.0, 3.0
p.val = 1.0

p = pageP.appendFloat('Flockmaxspeed', label='群れ 最大速度 Max speed')[0]
p.default, p.normMin, p.normMax = 1.0, 0.1, 3.0
p.val = 1.0

p = pageP.appendToggle('Trail', label='軌跡を残す Trail')[0]
p.default = True
p.val = True

p = pageP.appendToggle('Glow', label='発光 Glow')[0]
p.default = True
p.val = True

p = pageP.appendToggle('Bgdark', label='背景 Dark background')[0]
p.default = True
p.val = True

pageI = comp.appendCustomPage('Interaction')

p = pageI.appendMenu('Interactionmode', label='反応モード Reaction mode')[0]
p.menuNames = ['repel', 'attract', 'swirl', 'none']
p.menuLabels = ['反発', '吸引', '渦', '無効']
p.default = 'repel'
p.val = 'repel'

p = pageI.appendFloat('Interactionstrength', label='反応の強さ Strength')[0]
p.default, p.normMin, p.normMax = 1.2, 0.0, 4.0
p.val = 1.2

p = pageI.appendFloat('Interactionradius', label='反応の半径 Radius (world units)')[0]
p.default, p.normMin, p.normMax = 0.35, 0.05, 1.5
p.val = 0.35

p = pageI.appendToggle('Mouseenabled', label='マウス / タッチ Mouse')[0]
p.default = True
p.val = True

p = pageI.appendToggle('Cameraenabled', label='カメラで動き検知 Camera')[0]
p.default = False
p.val = False

p = pageI.appendToggle('Lidarenabled', label='LiDAR 有効')[0]
p.default = False
p.val = False

p = pageI.appendStr('Lidarhost', label='LiDAR ブリッジ host')[0]
p.default = 'localhost'
p.val = 'localhost'

p = pageI.appendInt('Lidarport', label='LiDAR ブリッジ port')[0]
p.default = 8765
p.val = 8765

p = pageI.appendFloat('Lidarrangem', label='検知範囲 Range (m)')[0]
p.default, p.normMin, p.normMax = 4.0, 1.0, 15.0
p.val = 4.0

p = pageI.appendFloat('Lidarrotationdeg', label='設置向き補正 Rotation (deg)')[0]
p.default, p.normMin, p.normMax = 0.0, -180.0, 180.0
p.val = 0.0

p = pageI.appendToggle('Lidarflip', label='左右反転 Flip')[0]
p.default = False
p.val = False

# ---------------------------------------------------------------------------
# Sensor inputs
# ---------------------------------------------------------------------------

videoin = mk(comp, videodeviceinTOP, 'videodevicein1', -400, 400)
videoin.par.active.expr = "parent().par.Cameraenabled.eval()"

moviein = mk(comp, moviefileinTOP, 'moviefilein1', -400, 300)
moviein.par.file.expr = "parent().par.Imagefile.eval()"

panel1 = mk(comp, panelCHOP, 'panel1', -400, 200)
# par.component is set further below, once container1 exists -- a Window
# COMP is NOT a Panel Component itself (confirmed live: pointing
# par.component straight at a Window COMP never produces any channels).
# The mouse-tracking surface has to be an actual Panel Component (here,
# a Container COMP with the final TOP as its Background TOP), which the
# Window COMP then displays via par.winop.
# Also: 'u'/'v' only update on an actual mouse-button press-and-hold, not
# on hover. For continuous hover-based tracking, use 'insideu'/'insidev'
# (gated by 'inside') instead -- confirmed live by moving the mouse over
# the output window and reading these channels back.
panel1.par.select = 'insideu insidev inside lselect'

lidarpoints = mk(comp, tableDAT, 'lidar_points', -400, 100)
lidarpoints.clear()
lidarpoints.appendRow(['a', 'd'])

wscallbacks = mk(comp, textDAT, 'websocket1_callbacks', -550, 0)
wscallbacks.text = '''# Parses JSON scans from hokuyo_bridge.py and writes them into lidar_points
import json

def onConnect(dat):
	return

def onDisconnect(dat):
	return

def onReceiveText(dat, rowIndex, message):
	try:
		msg = json.loads(message)
	except Exception:
		return
	if msg.get('type') != 'lidar':
		return
	points = msg.get('points', [])
	# Use dat (the WebSocket DAT passed into every callback) rather than a
	# relative op('../lidar_points') lookup -- confirmed live that relative
	# paths inside this particular callback don't resolve the way they do
	# inside a Script CHOP's onCook, even though both scripts sit at the
	# same network depth.
	tbl = dat.parent().op('lidar_points')
	tbl.clear()
	tbl.appendRow(['a', 'd'])
	for pt in points:
		a = pt.get('a')
		d = pt.get('d')
		if a is None or d is None:
			continue
		tbl.appendRow([a, d])
	return

def onReceiveBinary(dat, contents):
	return

def onReceivePing(dat, contents):
	dat.sendPong(contents)
	return

def onReceivePong(dat, contents):
	return

def onMonitorMessage(dat, message):
	return
'''

websocket1 = mk(comp, websocketDAT, 'websocket1', -400, 0)
# NOTE: these three parameter names (netaddress / port / active / callbacks)
# follow the standard pattern used by TD's other network DATs; if your
# build labels them slightly differently, these are the four lines to fix.
websocket1.par.netaddress.expr = "parent().par.Lidarhost.eval()"
websocket1.par.port.expr = "parent().par.Lidarport.eval()"
websocket1.par.active.expr = "parent().par.Lidarenabled.eval()"
websocket1.par.callbacks = wscallbacks

# ---------------------------------------------------------------------------
# Geometry COMP -- created first; the shape SOPs below are built INSIDE it
# (a Geometry COMP renders whichever of its own internal SOPs has its
# Render flag on -- it has no external SOP input connector).
# ---------------------------------------------------------------------------

geo1 = mk(comp, geometryCOMP, 'geo1', 300, 100)

# ---------------------------------------------------------------------------
# Shape geometry (SOPs, built inside geo1)
# ---------------------------------------------------------------------------

shape_circle = mk(geo1, circleSOP, 'shape_circle', 0, 400)
shape_circle.par.type = 'poly'
# circle / square / triangle all come from the same N-gon, switched by side count
shape_circle.par.divs.expr = (
    # parent(2) -- this node lives inside geo1, so parent() is geo1 itself;
    # the Shape custom parameter is two levels up, on particleSystem1.
    "3 if parent(2).par.Shape.eval() == 'triangle' "
    "else (4 if parent(2).par.Shape.eval() == 'square' else 32)"
)
shape_circle.par.radx = 0.5
shape_circle.par.rady = 0.5

star_callbacks = mk(geo1, textDAT, 'shape_star_callbacks', -150, 300)
star_callbacks.text = '''# Builds a flat 5-point star as a triangle fan (concave 10-gons can render
# incorrectly if left as one polygon, so this fans every edge to the
# center instead -- always renders correctly regardless of concavity).
import math

def onCook(scriptOp):
	scriptOp.clear()
	spikes = 5
	outer_r = 0.5
	inner_r = 0.5 / 4.5
	rot = (math.pi / 2) * 3
	step = math.pi / spikes
	boundary = []
	for i in range(spikes):
		boundary.append((math.cos(rot) * outer_r, math.sin(rot) * outer_r))
		rot += step
		boundary.append((math.cos(rot) * inner_r, math.sin(rot) * inner_r))
		rot += step

	center = scriptOp.appendPoint()
	center.x, center.y, center.z = 0, 0, 0

	pts = []
	for (bx, by) in boundary:
		pt = scriptOp.appendPoint()
		pt.x, pt.y, pt.z = bx, by, 0
		pts.append(pt)

	n = len(pts)
	for i in range(n):
		p1 = pts[i]
		p2 = pts[(i + 1) % n]
		poly = scriptOp.appendPoly(3, closed=True, addPoints=False)
		poly[0].point = center
		poly[1].point = p1
		poly[2].point = p2
	return
'''

shape_star = mk(geo1, scriptSOP, 'shape_star', 0, 300)
shape_star.par.callbacks = star_callbacks

shape_image = mk(geo1, gridSOP, 'shape_image', 0, 200)
shape_image.par.sizex = 1.0
shape_image.par.sizey = 1.0

shapeswitch = mk(geo1, switchSOP, 'shapeSwitch', 0, 100)
shape_circle.outputConnectors[0].connect(shapeswitch.inputConnectors[0])
shape_star.outputConnectors[0].connect(shapeswitch.inputConnectors[1])
shape_image.outputConnectors[0].connect(shapeswitch.inputConnectors[2])
shapeswitch.par.input.expr = (
    # parent(2) -- same reasoning as shape_circle.par.divs above.
    "1 if parent(2).par.Shape.eval() == 'star' "
    "else (2 if parent(2).par.Shape.eval() == 'image' else 0)"
)
# Only the switch's output should actually render inside the Geometry COMP.
shape_circle.render = False
shape_star.render = False
shape_image.render = False
shapeswitch.render = True
shapeswitch.display = True

# ---------------------------------------------------------------------------
# Material
# ---------------------------------------------------------------------------

mat1 = mk(comp, constantMAT, 'mat1', 150, 100)
mat1.par.colorr, mat1.par.colorg, mat1.par.colorb = 1.0, 1.0, 1.0
mat1.par.colormap.expr = "op('../moviefilein1') if parent().par.Shape.eval() == 'image' else ''"

# ---------------------------------------------------------------------------
# Particle simulation (Script CHOP) -- the actual port of the JS logic
# ---------------------------------------------------------------------------

sim_callbacks = mk(comp, textDAT, 'particleSim_callbacks', -150, 0)
sim_callbacks.text = r'''import math
import numpy as np

# Persistent sim state across cooks (module-level, like the browser's JS
# in-memory particle array -- resets if the .toe is reopened, which is fine).
_P = None
_hueBase = [0.0]
_prevCam = [None]

WORLD_SCALE = 0.0035   # tune particle "pixel size" -> world units
STAGE_HALF = 1.15      # particles wrap at +/- this (stage is roughly -1..1)


def _ensure(n):
	global _P
	if _P is None:
		_P = {k: np.zeros(0) for k in (
			'x', 'y', 'vx', 'vy', 'ix', 'iy', 'phase', 'rot', 'spin',
			'hue', 'gradt', 'basesize', 'swirlr', 'swirla', 'life')}
	cur = len(_P['x'])
	if n > cur:
		add = n - cur
		ang = np.random.uniform(0, math.tau, add)
		spd = 0.3 + np.random.random(add) * 0.7

		def cat(key, vals):
			_P[key] = np.concatenate([_P[key], vals])

		cat('x', np.random.uniform(-1, 1, add))
		cat('y', np.random.uniform(-1, 1, add))
		cat('vx', np.cos(ang) * spd)
		cat('vy', np.sin(ang) * spd)
		cat('ix', np.zeros(add))
		cat('iy', np.zeros(add))
		cat('phase', np.random.uniform(0, math.tau, add))
		cat('rot', np.random.uniform(0, math.tau, add))
		cat('spin', np.random.uniform(-0.02, 0.02, add))
		cat('hue', np.random.uniform(0, 360, add))
		cat('gradt', np.random.random(add))
		cat('basesize', 0.4 + np.random.random(add) * 1.0)
		cat('swirlr', 0.1 + np.random.random(add) * 0.9)
		cat('swirla', np.random.uniform(0, math.tau, add))
		cat('life', np.random.random(add))
	elif n < cur:
		for k in _P:
			_P[k] = _P[k][:n]


def _gather_influencers(comp, mouse_on, camera_on, lidar_on):
	xs, ys, ws = [], [], []

	if mouse_on:
		panel = op('../panel1')
		if panel is not None:
			try:
				if panel['inside'].eval() > 0.5:
					u = panel['insideu'].eval()
					v = panel['insidev'].eval()
					clicked = panel['lselect'].eval() > 0.5
					xs.append(u * 2 - 1)
					ys.append(v * 2 - 1)
					ws.append(3.5 if clicked else 1.2)
			except Exception:
				pass

	if camera_on:
		cam = op('../videodevicein1')
		if cam is not None and cam.width > 0:
			try:
				arr = cam.numpyArray(delayed=True)
			except Exception:
				arr = None
			if arr is not None:
				small = arr[::16, ::16, :3]
				gray = small.mean(axis=2)
				prev = _prevCam[0]
				if prev is not None and prev.shape == gray.shape:
					diff = np.abs(gray - prev)
					mask = diff > 0.08
					yi, xi = np.nonzero(mask)
					if len(xi):
						h, w = gray.shape
						nx = (xi / max(w - 1, 1)) * 2 - 1
						# TOP row 0 is the bottom in TD's numpyArray convention
						ny = (yi / max(h - 1, 1)) * 2 - 1
						xs.extend(nx.tolist())
						ys.extend(ny.tolist())
						ws.extend((0.6 + diff[yi, xi]).tolist())
				_prevCam[0] = gray

	if lidar_on:
		tbl = op('../lidar_points')
		if tbl is not None and tbl.numRows > 1:
			rangem = max(0.1, comp.par.Lidarrangem.eval())
			rot = math.radians(comp.par.Lidarrotationdeg.eval())
			flip = -1.0 if comp.par.Lidarflip.eval() else 1.0
			for r in range(1, tbl.numRows):
				try:
					a = float(tbl[r, 0].val) + rot
					d = float(tbl[r, 1].val) / 1000.0
				except Exception:
					continue
				if d <= 0:
					continue
				lx = math.sin(a) * d * flip
				ly = math.cos(a) * d
				xs.append(lx / rangem)
				ys.append(ly / rangem - 1.0)
				ws.append(1.0)

	if not xs:
		return None, None, None
	xs = np.asarray(xs, dtype=np.float64)
	ys = np.asarray(ys, dtype=np.float64)
	ws = np.asarray(ws, dtype=np.float64)
	MAXN = 300
	if len(xs) > MAXN:
		idx = np.random.choice(len(xs), MAXN, replace=False)
		xs, ys, ws = xs[idx], ys[idx], ws[idx]
	return xs, ys, ws


def onGetCookLevel(scriptOp):
	# This CHOP has no CHOP inputs and the custom parameters it reads don't
	# change on their own, so TD's dependency tracking has nothing to tell
	# it to recook every frame. Forcing CookLevel.ALWAYS makes the particle
	# simulation actually advance during realtime playback instead of
	# freezing on the first cooked frame.
	return CookLevel.ALWAYS


def onCook(scriptOp):
	comp = parent()
	par = comp.par

	count = max(1, int(par.Count.eval()))
	speed = par.Speed.eval()
	size = par.Size.eval()
	sizevar = par.Sizevar.eval()
	shape = par.Shape.eval()
	colormode = par.Colormode.eval()
	motion = par.Motion.eval()

	imode = par.Interactionmode.eval()
	istrength = par.Interactionstrength.eval()
	iradius = max(0.01, par.Interactionradius.eval())
	mouse_on = par.Mouseenabled.eval()
	camera_on = par.Cameraenabled.eval()
	lidar_on = par.Lidarenabled.eval()

	_ensure(count)
	P = _P

	_hueBase[0] = (_hueBase[0] + 0.3 * speed) % 360.0

	ixs, iys, iws = _gather_influencers(comp, mouse_on, camera_on, lidar_on)

	if ixs is not None and imode != 'none':
		dx = P['x'][:, None] - ixs[None, :]
		dy = P['y'][:, None] - iys[None, :]
		dist = np.sqrt(dx * dx + dy * dy) + 1e-4
		within = dist < iradius
		falloff = np.where(within, (1 - dist / iradius) * iws[None, :], 0.0)
		if imode == 'repel':
			fx = np.sum((dx / dist) * falloff, axis=1) * istrength
			fy = np.sum((dy / dist) * falloff, axis=1) * istrength
		elif imode == 'attract':
			fx = -np.sum((dx / dist) * falloff, axis=1) * istrength
			fy = -np.sum((dy / dist) * falloff, axis=1) * istrength
		else:  # swirl
			fx = np.sum((-dy / dist) * falloff, axis=1) * istrength
			fy = np.sum((dx / dist) * falloff, axis=1) * istrength
		P['ix'] = P['ix'] * 0.9 + fx * 0.02
		P['iy'] = P['iy'] * 0.9 + fy * 0.02
	else:
		P['ix'] = P['ix'] * 0.92
		P['iy'] = P['iy'] * 0.92

	mag = np.sqrt(P['ix'] ** 2 + P['iy'] ** 2)
	over = mag > 0.05
	scale = np.where(over, 0.05 / np.maximum(mag, 1e-6), 1.0)
	P['ix'] = P['ix'] * scale
	P['iy'] = P['iy'] * scale

	P['phase'] = P['phase'] + 0.02 * speed

	if motion == 'drift':
		P['x'] = P['x'] + (P['vx'] + np.sin(P['phase']) * 0.3) * speed * 0.004
		P['y'] = P['y'] + (P['vy'] + np.cos(P['phase'] * 0.8) * 0.3) * speed * 0.004
	elif motion == 'rise':
		P['x'] = P['x'] + np.sin(P['phase']) * 0.5 * speed * 0.004
		P['y'] = P['y'] + (0.4 + np.abs(P['vy'])) * speed * 0.004
	elif motion == 'fall':
		P['x'] = P['x'] + np.sin(P['phase']) * 0.5 * speed * 0.004
		P['y'] = P['y'] - (0.4 + np.abs(P['vy'])) * speed * 0.004
	elif motion == 'swirl':
		P['swirla'] = P['swirla'] + 0.01 * speed * (1 + P['basesize'] * 0.2)
		P['x'] = np.cos(P['swirla']) * P['swirlr']
		P['y'] = np.sin(P['swirla']) * P['swirlr'] * 0.7
		P['swirlr'] = P['swirlr'] - 0.0008 * speed
		wrap = P['swirlr'] < 0.03
		nwrap = int(wrap.sum())
		if nwrap:
			P['swirlr'][wrap] = 0.2 + np.random.random(nwrap) * 0.8
	elif motion == 'burst':
		P['x'] = P['x'] + P['vx'] * speed * 0.01
		P['y'] = P['y'] + P['vy'] * speed * 0.01
		P['life'] = P['life'] - 0.004 * speed
		dead = P['life'] <= 0
		ndead = int(dead.sum())
		if ndead:
			P['x'][dead] = 0.0
			P['y'][dead] = 0.0
			P['life'][dead] = 1.0
			ang = np.random.uniform(0, math.tau, ndead)
			spd = 0.3 + np.random.random(ndead) * 0.7
			P['vx'][dead] = np.cos(ang) * spd
			P['vy'][dead] = np.sin(ang) * spd
	elif motion == 'flock':
		# Classic boids: separation (don't crowd close neighbors), alignment
		# (match nearby heading), cohesion (drift toward the local group's
		# center). O(count^2) neighbor search -- fine at the default Count,
		# but very high Count values will cost framerate.
		fr = max(0.02, par.Flockradius.eval())
		wsep = par.Flockseparation.eval()
		wali = par.Flockalignment.eval()
		wcoh = par.Flockcohesion.eval()
		maxspd = max(0.05, par.Flockmaxspeed.eval())

		dxm = P['x'][:, None] - P['x'][None, :]
		dym = P['y'][:, None] - P['y'][None, :]
		distm = np.sqrt(dxm * dxm + dym * dym)
		np.fill_diagonal(distm, np.inf)
		neighbor = distm < fr
		ncount = neighbor.sum(axis=1)
		has_neighbors = ncount > 0
		safe_n = np.maximum(ncount, 1)
		nb = neighbor.astype(np.float64)

		# The diagonal's np.inf (and the all-zero rows for isolated particles)
		# make the Accelerate/BLAS backend behind these matmuls raise cosmetic
		# RuntimeWarnings (divide-by-zero/overflow/invalid) even though every
		# value actually used below is masked or clamped to something finite.
		with np.errstate(all='ignore'):
			inv = np.where(neighbor, 1.0 / np.maximum(distm, 1e-3), 0.0)
			sep_x = (dxm * inv).sum(axis=1)
			sep_y = (dym * inv).sum(axis=1)

			avg_vx = (nb @ P['vx']) / safe_n
			avg_vy = (nb @ P['vy']) / safe_n
			ali_x = avg_vx - P['vx']
			ali_y = avg_vy - P['vy']

			avg_x = (nb @ P['x']) / safe_n
			avg_y = (nb @ P['y']) / safe_n
			coh_x = avg_x - P['x']
			coh_y = avg_y - P['y']

		ax = np.where(has_neighbors, sep_x * wsep + ali_x * wali + coh_x * wcoh, 0.0)
		ay = np.where(has_neighbors, sep_y * wsep + ali_y * wali + coh_y * wcoh, 0.0)

		P['vx'] = P['vx'] + ax * 0.02 * speed
		P['vy'] = P['vy'] + ay * 0.02 * speed

		# gentle wander keeps an isolated/resting flock from freezing solid
		P['vx'] = P['vx'] + np.sin(P['phase']) * 0.001 * speed
		P['vy'] = P['vy'] + np.cos(P['phase'] * 0.8) * 0.001 * speed

		spdm = np.sqrt(P['vx'] ** 2 + P['vy'] ** 2)
		overspd = spdm > maxspd
		spdscale = np.where(overspd, maxspd / np.maximum(spdm, 1e-6), 1.0)
		P['vx'] = P['vx'] * spdscale
		P['vy'] = P['vy'] * spdscale

		P['x'] = P['x'] + P['vx'] * speed * 0.01
		P['y'] = P['y'] + P['vy'] * speed * 0.01
		P['rot'] = np.arctan2(P['vy'], P['vx'])

	P['x'] = P['x'] + P['ix']
	P['y'] = P['y'] + P['iy']
	P['rot'] = P['rot'] + P['spin'] * speed + P['ix'] * 0.5

	if motion != 'burst':
		P['x'] = np.where(P['x'] > STAGE_HALF, -STAGE_HALF,
		          np.where(P['x'] < -STAGE_HALF, STAGE_HALF, P['x']))
		P['y'] = np.where(P['y'] > STAGE_HALF, -STAGE_HALF,
		          np.where(P['y'] < -STAGE_HALF, STAGE_HALF, P['y']))

	sizes = size * (1 - sizevar * 0.5 + P['basesize'] * sizevar * 0.5)
	sizes = np.maximum(sizes, 0.3) * WORLD_SCALE

	if colormode == 'white':
		rC = np.ones(count); gC = np.ones(count); bC = np.ones(count)
	elif colormode == 'single':
		rC = np.full(count, par.Singlecolorr.eval())
		gC = np.full(count, par.Singlecolorg.eval())
		bC = np.full(count, par.Singlecolorb.eval())
	elif colormode == 'gradient':
		c1 = (par.Gradcolor1r.eval(), par.Gradcolor1g.eval(), par.Gradcolor1b.eval())
		c2 = (par.Gradcolor2r.eval(), par.Gradcolor2g.eval(), par.Gradcolor2b.eval())
		t = P['gradt']
		rC = c1[0] + (c2[0] - c1[0]) * t
		gC = c1[1] + (c2[1] - c1[1]) * t
		bC = c1[2] + (c2[2] - c1[2]) * t
	else:  # rainbow
		import colorsys
		hue = ((_hueBase[0] + P['hue']) % 360.0) / 360.0
		rC = np.zeros(count); gC = np.zeros(count); bC = np.zeros(count)
		for i in range(count):
			rC[i], gC[i], bC[i] = colorsys.hls_to_rgb(hue[i], 0.6, 0.7)

	if shape == 'image':
		# keep the uploaded image's own colors regardless of color mode,
		# matching the HTML version's behaviour
		rC = np.ones(count); gC = np.ones(count); bC = np.ones(count)

	rz = np.degrees(P['rot'])
	if shape == 'square':
		rz = rz + 45.0

	alpha = P['life'] if motion == 'burst' else np.ones(count)

	scriptOp.clear()
	scriptOp.numSamples = count
	names = ('tx', 'ty', 'tz', 'rx', 'ry', 'rz', 'sx', 'sy', 'sz', 'r', 'g', 'b', 'a')
	chans = {n: scriptOp.appendChan(n) for n in names}

	chans['tx'].vals = P['x'].tolist()
	chans['ty'].vals = P['y'].tolist()
	chans['tz'].vals = [0.0] * count
	chans['rx'].vals = [0.0] * count
	chans['ry'].vals = [0.0] * count
	chans['rz'].vals = rz.tolist()
	chans['sx'].vals = sizes.tolist()
	chans['sy'].vals = sizes.tolist()
	chans['sz'].vals = sizes.tolist()
	chans['r'].vals = rC.tolist() if hasattr(rC, 'tolist') else list(rC)
	chans['g'].vals = gC.tolist() if hasattr(gC, 'tolist') else list(gC)
	chans['b'].vals = bC.tolist() if hasattr(bC, 'tolist') else list(bC)
	chans['a'].vals = alpha.tolist() if hasattr(alpha, 'tolist') else list(alpha)
	return
'''

particlesim = mk(comp, scriptCHOP, 'particleSim', 150, 0)
particlesim.par.callbacks = sim_callbacks

# ---------------------------------------------------------------------------
# Geometry / camera / render
# ---------------------------------------------------------------------------

geo1.par.material = mat1
geo1.par.instancing = True
geo1.par.instancecountmode = 'oplength'
geo1.par.instanceop = particlesim
geo1.par.instancetx = 'tx'
geo1.par.instancety = 'ty'
geo1.par.instancetz = 'tz'
geo1.par.instancerx = 'rx'
geo1.par.instancery = 'ry'
geo1.par.instancerz = 'rz'
geo1.par.instancesx = 'sx'
geo1.par.instancesy = 'sy'
geo1.par.instancesz = 'sz'
geo1.par.instancer = 'r'
geo1.par.instanceg = 'g'
geo1.par.instanceb = 'b'
geo1.par.instancea = 'a'
geo1.par.instancecolormode = 'multiply'

camera1 = mk(comp, cameraCOMP, 'camera1', 300, 200)
camera1.par.tz = 2.6
# NOTE: parameter name for the orthographic toggle / width is the one
# piece of Camera COMP I'm least sure of the exact label for -- if
# `ortho`/`orthowidth` don't exist under those names in your build, switch
# this camera to Orthographic projection by hand in its parameters instead.
try:
    camera1.par.ortho = True
    camera1.par.orthowidth = 2.3
except Exception:
    pass

render1 = mk(comp, renderTOP, 'render1', 450, 150)
render1.par.camera = camera1
render1.par.geometry = geo1
render1.par.lights = ''
render1.par.bgcolora = 0.0

bloom1 = mk(comp, bloomTOP, 'bloom1', 600, 200)
render1.outputConnectors[0].connect(bloom1.inputConnectors[0])

glowswitch = mk(comp, switchTOP, 'glowSwitch1', 750, 150)
render1.outputConnectors[0].connect(glowswitch.inputConnectors[0])
bloom1.outputConnectors[0].connect(glowswitch.inputConnectors[1])
glowswitch.par.index.expr = "1 if parent().par.Glow.eval() else 0"

# --- trail (feedback) ---
level1 = mk(comp, levelTOP, 'level1', 900, 300)
level1.par.opacity = 0.86

composite1 = mk(comp, compositeTOP, 'composite1', 1050, 250)
composite1.par.operand = 'over'

feedback1 = mk(comp, feedbackTOP, 'feedback1', 900, 400)
# NOTE: on some TD builds this parameter is simply called "Top"; if the
# attribute below errors, check feedback1's parameter page for the exact
# name (it should be the only parameter pointing at another TOP).
feedback1.par.top = composite1
# Feedback TOP also needs something wired into its own input 0 -- it's
# what gets passed through on the reset frame / while feedback is
# disabled. Without it TD reports "Not enough sources specified".
glowswitch.outputConnectors[0].connect(feedback1.inputConnectors[0])

feedback1.outputConnectors[0].connect(level1.inputConnectors[0])
# Composite TOP 'over': input 0 is the foreground (drawn on top), input 1
# is the background -- so the new frame (glowswitch) must be input 0 and
# the decayed trail (level1) input 1, or the new particles would be hidden
# behind the accumulated trail.
glowswitch.outputConnectors[0].connect(composite1.inputConnectors[0])
level1.outputConnectors[0].connect(composite1.inputConnectors[1])

trailswitch = mk(comp, switchTOP, 'trailSwitch1', 1200, 200)
glowswitch.outputConnectors[0].connect(trailswitch.inputConnectors[0])
composite1.outputConnectors[0].connect(trailswitch.inputConnectors[1])
trailswitch.par.index.expr = "1 if parent().par.Trail.eval() else 0"

bgconstant = mk(comp, constantTOP, 'bgConstant1', 1200, 50)
bgconstant.par.colorr.expr = "0 if parent().par.Bgdark.eval() else 1"
bgconstant.par.colorg.expr = "0 if parent().par.Bgdark.eval() else 1"
bgconstant.par.colorb.expr = "0 if parent().par.Bgdark.eval() else 1"

composite2 = mk(comp, compositeTOP, 'composite2', 1350, 125)
composite2.par.operand = 'over'
# Same input-order rule: the particles (trailswitch) are the foreground
# (input 0), the opaque background color (bgconstant) is input 1 -- the
# earlier swapped order made the opaque background fully occlude the
# particles, rendering solid black.
trailswitch.outputConnectors[0].connect(composite2.inputConnectors[0])
bgconstant.outputConnectors[0].connect(composite2.inputConnectors[1])

# ---------------------------------------------------------------------------
# Output window (point this at the projector's monitor)
# ---------------------------------------------------------------------------

# A Container COMP with the final TOP as its Background TOP is what actually
# makes the display mouse-interactive -- a Window COMP showing a TOP
# directly (or via an OP Viewer COMP) never produced any Panel CHOP
# channels in live testing, even with Window's "Allow Viewer Interaction"
# and OP Viewer's "Interactive" both on. Container + Background TOP did.
container1 = mk(comp, containerCOMP, 'container1', 1420, 125)
container1.par.top = composite2
container1.par.topfill = 'best'
panel1.par.component = container1

window1 = mk(comp, windowCOMP, 'window1', 1500, 125)
window1.par.winop = container1
window1.par.borders = True  # turn off (and set display below) once positioned on the projector
# NOTE: there's no single "Fullscreen" toggle on Window COMP -- set
# par.display to your projector's monitor index and par.borders = False,
# which is TD's way of making the window fill that monitor borderlessly.
# window1.par.display = 1      # uncomment and set to your projector's monitor index

# IMPORTANT: a Window COMP never opens its real, OS-level window on its own --
# what's visible inside TD's own network editor is just a static preview
# thumbnail of window1, which never receives real mouse clicks (confirmed live:
# clicking that thumbnail produced zero Panel CHOP events). Mouse/click
# interaction only works once this actual floating window is open, so pulse it
# open here and again every time the project is loaded/started.
window1.par.winopen.pulse()

onstart1 = mk(comp, executeDAT, 'onstart1', 1500, 200)
onstart1.par.start = True
onstart1.text = (
	"def onStart():\n"
	"\top('window1').par.winopen.pulse()\n"
	"\treturn\n"
)

print('particleSystem1 built. Open its "Particles" / "Interaction" custom parameter pages,')
print('set window1.par.display to your projector display index, then turn off window1.par.borders.')
print('A real output window (not the network-editor preview) just opened -- click INSIDE that window, not the thumbnail in the network editor, for mouse/click interaction to work.')
