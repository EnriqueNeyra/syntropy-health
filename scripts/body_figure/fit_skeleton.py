"""Fits the skeleton of Blender Studio's Human Base Meshes bundle (v1.4.1, CC0) inside one of its bodies, bone group by
bone group, writes where each bone lies in the front view (PREFIX-bones.json, read by areas.py), then renders.

    uv run --no-project --python 3.13 --with bpy==5.3.1 python -I scripts/body_figure/fit_skeleton.py -- \
        human_base_meshes_bundle.blend OUTDIR male 1160 2000 96 front base,lit male

Usage: fit_skeleton.py -- BLEND OUTDIR BODY(male|female) W H SAMPLES VIEWS(front,side,none) STYLES(base,lit,debug) [PREFIX]
The Scans page's figures are OUTDIR/PREFIX-base.png and -lit.png, made smaller as WebP (app/static/img/body)."""
import json
import math
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

a = sys.argv[sys.argv.index("--") + 1:]
blend, out, which = a[:3]; W, H, SPP = (int(x) for x in a[3:6]); views = a[6].split(","); styles = a[7].split(",")
prefix = a[8] if len(a) > 8 else "body"
bpy.ops.wm.open_mainfile(filepath=blend)
body_col = bpy.data.collections[{"male": "Body Male - Realistic", "female": "Body Female - Realistic"}[which]]
skel_src = [o for o in bpy.data.collections["Skeleton - Realistic"].all_objects if o.type == "MESH"]
body_objs = [o for o in body_col.all_objects if o.type == "MESH"]
body = next(o for o in body_objs if "eye" not in o.name)

sc = bpy.data.scenes.new("shot")
for o in body_objs + skel_src:
    sc.collection.objects.link(o); o.hide_render = False; o.hide_viewport = False
    for m in o.modifiers:
        m.show_render = m.type != "MASK"; m.show_viewport = m.type != "MASK"
        if m.type == "SUBSURF": m.levels = min(2, max(m.levels, m.render_levels))
        if m.type == "MULTIRES": m.levels = min(2, m.total_levels)
bpy.context.window.scene = sc
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()

# ---------- the body as points and as a surface ----------
e = body.evaluated_get(dg); me = e.to_mesh()
co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
M = np.array(e.matrix_world); B = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
polys = [tuple(p.vertices) for p in me.polygons]
bvh = BVHTree.FromPolygons([tuple(v) for v in B], polys)
e.to_mesh_clear()
floor, top = B[:, 2].min(), B[:, 2].max(); Hb = top - floor
cxb = (B[:, 0].min() + B[:, 0].max()) / 2
print(f"BODY verts {len(B)} floor {floor:.3f} top {top:.3f} height {Hb:.3f} cx {cxb:.3f}")

def signed(p):
    """Distance to the skin: negative inside the body."""
    loc, nrm, _, d = bvh.find_nearest(Vector(p))
    return d if (Vector(p) - loc).dot(nrm) > 0 else -d

def zslice(P, z, h=0.004): return P[np.abs(P[:, 2] - z) < h]

# Crotch: the lowest level at which the body is joined across the centre line.
crotch = next(z for z in np.arange(floor + 0.30 * Hb, floor + 0.62 * Hb, 0.002) if (np.abs(zslice(B, z)[:, 0] - cxb) < 0.006).any())
print(f"crotch z {crotch:.3f} ({(crotch - floor) / Hb:.3f} H)")

def side_landmarks(s):
    """Joint centres of the body's arm and leg on one side (s=+1 is the figure's left)."""
    X = s * (B[:, 0] - cxb)
    P = B[X > 0]; PX = X[X > 0]
    # Where the arm separates from the trunk, level by level.
    gaps = {}
    for z in np.arange(floor + 0.82 * Hb, floor + 0.30 * Hb, -0.004):
        m = np.abs(P[:, 2] - z) < 0.004
        xs = np.sort(PX[m]); xs = xs[xs > 0.06]
        if len(xs) < 8: continue
        d = np.diff(xs); i = int(np.argmax(d))
        if d[i] > 0.012: gaps[round(float(z), 3)] = (xs[i] + xs[i + 1]) / 2
    zs = sorted(gaps, reverse=True); z_ap = zs[0]
    # Keep only the run of levels that continues down from the armpit.
    run = [zs[0]]
    for z in zs[1:]:
        if run[-1] - z > 0.0081: break
        run.append(z)
    gz = np.array(run[::-1]); gx = np.array([gaps[z] for z in run[::-1]])
    inarm = (P[:, 2] < z_ap + 0.004) & (P[:, 2] > gz[0] - 0.004) & (PX > np.interp(P[:, 2], gz, gx))
    A = P[inarm]
    c = A.mean(0); ax = np.linalg.svd(A - c, full_matrices=False)[2][0]
    if ax[2] > 0: ax = -ax                                    # points from shoulder to fingertips
    u = np.cross(ax, [0, 1, 0]); u /= np.linalg.norm(u); v = np.cross(ax, u)
    t = (A - c) @ ax; pu = (A - c) @ u; pv = (A - c) @ v
    sinh = math.hypot(ax[0], ax[1])
    bins = []
    for t0 in np.arange(t.min(), t.max(), 0.008):
        m = (t >= t0) & (t < t0 + 0.008)
        if m.sum() < 6: continue
        cu, cv = (pu[m].min() + pu[m].max()) / 2, (pv[m].min() + pv[m].max()) / 2
        p = c + (t0 + 0.004) * ax + cu * u + cv * v
        whole = p[2] + 0.065 * sinh < z_ap                    # not clipped by the armpit level
        bins.append((t0 + 0.004, p, (pu[m].max() - pu[m].min()) * (pv[m].max() - pv[m].min()), whole))
    whole = [b for b in bins if b[3]]
    tip_t = t.max(); tip = A[int(np.argmax(t))]
    L = tip_t - whole[0][0] + 0.06
    cand = [b for b in whole if tip_t - 0.40 * L <= b[0] <= tip_t - 0.16 * L]
    wb = min(cand, key=lambda b: b[2])
    wrist = wb[1] + 0.012 * ax
    # Shoulder: follow the upper arm's centre line up until it sits a set depth under the top of the shoulder.
    up = np.array([b[1] for b in whole[:14]]); uc = up.mean(0); ud = np.linalg.svd(up - uc, full_matrices=False)[2][0]
    if ud[2] > 0: ud = -ud
    # The upper arm's line leaves the skin over the top of the shoulder; the joint sits a set distance before that.
    p0 = whole[0][1]; hit = bvh.ray_cast(Vector(p0), Vector(-ud))
    sh = p0 - (hit[3] - 0.074 * Hb / 1.75) * ud
    lat = bvh.ray_cast(Vector(sh), Vector((s, 0, 0)))[3]; upd = bvh.ray_cast(Vector(sh), Vector((0, 0, 1)))[3]
    print(f"  shoulder {'L' if s > 0 else 'R'}: {(sh[2] - floor) / Hb:.3f} H, {abs(sh[0] - cxb):.3f} from centre, skin {lat * 1000:.0f} mm to the side, {upd * 1000:.0f} mm above")
    line = [sh] + [b[1] for b in whole if b[0] < wb[0]] + [wrist]
    # Palm's wide direction, for the roll of the hand.
    m = (t > wb[0] + 0.03) & (t < wb[0] + 0.09)
    Q = np.c_[pu[m], pv[m]]; Q = Q - Q.mean(0); w2 = np.linalg.svd(Q, full_matrices=False)[2][0]
    palm = w2[0] * u + w2[1] * v
    palm_c = min(bins, key=lambda b: abs(b[0] - (wb[0] + 0.075)))[1]
    # Leg centre line, level by level.
    Lg = P[(P[:, 2] < crotch - 0.01) & (PX < np.interp(P[:, 2], gz, gx, left=9, right=9))]
    lz, lc = [], []
    for z in np.arange(floor + 0.03, crotch - 0.012, 0.006):
        q = zslice(Lg, z, 0.004)
        if len(q) < 6: continue
        lz.append(z); lc.append(((q[:, 0].min() + q[:, 0].max()) / 2, (q[:, 1].min() + q[:, 1].max()) / 2))
    lz = np.array(lz); lc = np.array(lc)
    leg = lambda z: np.array([np.interp(z, lz, lc[:, 0]), np.interp(z, lz, lc[:, 1]), z])
    # Foot: its long axis on the floor, heel and toe.
    Fv = Lg[Lg[:, 2] < floor + 0.035][:, :2]; fc = Fv.mean(0); fa = np.linalg.svd(Fv - fc, full_matrices=False)[2][0]
    if fa[1] > 0: fa = -fa
    fn = np.array([-fa[1], fa[0]]); ft = (Fv - fc) @ fa; fp = (Fv - fc) @ fn
    foot = dict(c=fc, a=fa, n=fn, heel=ft.min(), toe=ft.max(), mid=(fp.min() + fp.max()) / 2)
    hipw = max(PX[(np.abs(P[:, 2] - z) < 0.004) & (PX < np.interp(z, gz, gx, left=9, right=9))].max() for z in np.arange(crotch, crotch + 0.12, 0.008))
    return dict(sh=sh, wrist=wrist, tip=tip, line=np.array(line), palm=palm, palm_c=palm_c, leg=leg, foot=foot, hipw=hipw, z_ap=z_ap, arm_ax=ax)

LM = {"L": side_landmarks(+1), "R": side_landmarks(-1)}
for k, v in LM.items():
    print(k, "shoulder", np.round(v["sh"], 3), "wrist", np.round(v["wrist"], 3), "tip", np.round(v["tip"], 3), "armpit z", v["z_ap"], "hip half-width", round(float(v["hipw"]), 3))

# Head: top, widths a little above the ears, and the chin.
def head_box(P, ztop, cx, drop):
    q = zslice(P, ztop - drop, 0.006); q = q[np.abs(q[:, 0] - cx) < 0.12]
    return q[:, 0].max() - q[:, 0].min(), q[:, 1].min(), q[:, 1].max()
prof = []
for z in np.arange(top - 0.10, top - 0.32, -0.003):
    q = zslice(B, z, 0.003); q = q[np.abs(q[:, 0] - cxb) < 0.02]
    if len(q): prof.append((z, q[:, 1].min()))
prof = np.array(prof)
lower = prof[prof[:, 0] < top - 0.16]; ichin = int(np.argmin(lower[:, 1])); chin_y = lower[ichin, 1]
chin_b = next((z for z, y in lower[ichin:] if y > chin_y + 0.02), lower[-1, 0])
print(f"head top {top:.3f} chin-bottom {chin_b:.3f} head height {top - chin_b:.3f}")

# ---------- the skeleton, baked to plain meshes in world space ----------
bones = {}
for o in skel_src:
    ev = o.evaluated_get(dg); m2 = bpy.data.meshes.new_from_object(ev, depsgraph=dg)
    m2.transform(ev.matrix_world)
    if ev.matrix_world.determinant() < 0: m2.flip_normals()
    no = bpy.data.objects.new("fit-" + o.name, m2); bones[o.name.replace("GEO-skeletion.", "")] = no
for o in skel_src: sc.collection.objects.unlink(o)
for no in bones.values(): sc.collection.objects.link(no)

def V(k):
    m2 = bones[k].data; c2 = np.empty(len(m2.vertices) * 3); m2.vertices.foreach_get("co", c2); return c2.reshape(-1, 3)
def setV(k, P):
    m2 = bones[k].data; m2.vertices.foreach_set("co", np.ascontiguousarray(P, dtype=np.float64).ravel()); m2.update()
SV = {k: V(k) for k in bones}
hipv = SV["hip"]; cxs = (hipv[:, 0].min() + hipv[:, 0].max()) / 2
sfloor = min(v[:, 2].min() for v in SV.values()); stop = SV["skull"][:, 2].max()
print(f"SKEL cx {cxs:.3f} floor {sfloor:.3f} top {stop:.3f}")

def rot_between(p, q):
    p = p / np.linalg.norm(p); q = q / np.linalg.norm(q); v = np.cross(p, q); c = float(p @ q); s = np.linalg.norm(v)
    if s < 1e-9: return np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]) / s
    return np.eye(3) + s * K + (1 - c) * K @ K
def rot_axis(axis, ang):
    k = axis / np.linalg.norm(axis); K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K
def simil(P0, Q0, P1, Q1, roll=None):
    """The move that takes segment P0-Q0 onto P1-Q1: turn, scale evenly, shift."""
    s = np.linalg.norm(Q1 - P1) / np.linalg.norm(Q0 - P0); R = rot_between(Q0 - P0, Q1 - P1)
    if roll is not None: R = roll(R) @ R
    return lambda X: P1 + s * (X - P0) @ R.T, s

FINGERS = ("thumb", "index", "middle", "ring", "little")
def limb_points(sd):
    s = 1 if sd == "L" else -1
    hu = SV[f"arm_humerus.{sd}"]; c = hu.mean(0); ax = np.linalg.svd(hu - c, full_matrices=False)[2][0]
    if ax[2] > 0: ax = -ax
    t = hu @ ax; S = hu[t <= t.min() + 0.045].mean(0); E = hu[t >= t.max() - 0.025].mean(0)
    fo = np.r_[SV[f"arm_radius.{sd}"], SV[f"arm_ulna.{sd}"]]; fax = np.linalg.svd(fo - fo.mean(0), full_matrices=False)[2][0]
    if fax[2] > 0: fax = -fax
    t = fo @ fax; Wr = fo[t >= t.max() - 0.012].mean(0)
    dm = SV[f"distal.middle.{sd}"]; hd = dm.mean(0) - Wr; Ft = dm[int(np.argmax(dm @ hd))]
    def tipmean(k):
        q = SV[k]; return q[q @ hd >= (q @ hd).max() - 0.01].mean(0)
    knuck = tipmean(f"metacarpal.index.{sd}") - tipmean(f"metacarpal.little.{sd}")
    fe = SV[f"leg_femur.{sd}"]; topm = fe[:, 2] > fe[:, 2].max() - 0.06; mx = s * (fe[:, 0] - cxs)
    Hj = fe[topm & (mx < mx[topm].min() + 0.046)].mean(0)
    ti = SV[f"leg_tibula.{sd}"]
    K = (fe[fe[:, 2] < fe[:, 2].min() + 0.03].mean(0) + ti[ti[:, 2] > ti[:, 2].max() - 0.02].mean(0)) / 2
    ta = SV[f"foot_talus.{sd}"]; A = np.array([(ta[:, 0].min() + ta[:, 0].max()) / 2, (ta[:, 1].min() + ta[:, 1].max()) / 2, ta[:, 2].max() - 0.01])
    return dict(S=S, E=E, W=Wr, F=Ft, knuck=knuck, H=Hj, K=K, A=A, trochw=mx.max())
SL = {sd: limb_points(sd) for sd in "LR"}
for sd in "LR": print("skel", sd, {k: np.round(v, 3).tolist() if hasattr(v, "shape") else round(float(v), 3) for k, v in SL[sd].items()})

# ---------- the head ----------
skull = SV["skull"]
ys_c = (lambda b: (b[1] + b[2]) / 2)(head_box(skull, stop, cxs, 0.08))
ws, _, _ = head_box(skull, stop, cxs, 0.08); ds = (lambda b: b[2] - b[1])(head_box(skull, stop, cxs, 0.08))
est = {}
for _ in range(3):
    sh0 = est.get("s", 1.0); wb_, yf, yb = head_box(B, top - 0.007, cxb, 0.08 * sh0)
    est = dict(breadth=(wb_ - 0.012) / ws, depth=(yb - yf - 0.012) / ds, height=(top - chin_b - 0.015) / (stop - skull[:, 2].min()))
    est["s"] = min(est["breadth"], est["depth"], est["height"]); yb_c = (yf + yb) / 2
s_h = est["s"]; print("skull scale estimates", {k: round(float(v), 3) for k, v in est.items()})
c_s = np.array([cxs, ys_c, stop]); c_b = np.array([cxb, yb_c, top - 0.007])
T_skull = lambda X: c_b + s_h * (X - c_s)

# ---------- the trunk: one smooth stretch from pelvis to the top of the neck ----------
k_all = Hb / (stop - sfloor)
hipw_b = (LM["L"]["hipw"] + LM["R"]["hipw"]); troch_s = SL["L"]["trochw"] + SL["R"]["trochw"]
sp = float(np.clip((hipw_b - 0.03) / troch_s, 0.9 * k_all, 1.05 * k_all))
z_pl, z_cr = hipv[:, 2].min(), hipv[:, 2].max()
z_sh = (SL["L"]["S"][2] + SL["R"]["S"][2]) / 2; sh_b = (LM["L"]["sh"] + LM["R"]["sh"] * [-1, 1, 1] + [2 * cxb, 0, 0]) / 2  # both sides, folded onto the left
c1 = SV["spine_cervical_c1"]; z_c1 = c1[:, 2].max(); y_c1 = (c1[:, 1].min() + c1[:, 1].max()) / 2
c1_b = T_skull(np.array([cxs, y_c1, z_c1]))
sx_sh = float((sh_b[0] - cxb) / (SL["L"]["S"][0] - cxs))
zb_pl = crotch + 0.012
ZS = np.array([z_pl, z_cr, z_sh, z_c1]); ZB = np.array([zb_pl, zb_pl + sp * (z_cr - z_pl), sh_b[2], c1_b[2]])
hz = zb_pl + sp * (SL["L"]["H"][2] - z_pl)
q = zslice(B, hz, 0.006); q = q[np.abs(q[:, 0] - cxb) < 0.10]; hip_y = q[:, 1].min() + 0.47 * (q[:, 1].max() - q[:, 1].min())
SX = np.array([sp, sx_sh, s_h])
print(f"trunk: overall {k_all:.3f} pelvis {sp:.3f} shoulders {sx_sh:.3f} head {s_h:.3f}; z map {np.round(ZS, 3)} -> {np.round(ZB, 3)} slopes {np.round(np.diff(ZB) / np.diff(ZS), 3)}")
def zmap(z):
    zz = np.interp(z, ZS, ZB)
    zz = np.where(z < ZS[0], ZB[0] + sp * (z - ZS[0]), zz); return np.where(z > ZS[-1], ZB[-1] + s_h * (z - ZS[-1]), zz)
TRUNK = [k for k in SV if k.split(".")[0] in ("hip", "sacral", "coccygeal", "ripcage", "clavicle", "shoulder_scapula") or k.startswith("spine_")]
TV = np.concatenate([SV[k] for k in TRUNK])
# Front to back, the spine follows the body's own back: level by level, the rearmost bone sits just under the skin.
G = np.arange(z_pl - 0.06, z_c1 + 0.03, 0.004); GZ = zmap(G); gsx = np.interp(G, ZS[1:], SX)
z_t1 = SV["spine_thoracic_t1"][:, 2].max(); z_sac = (SV["sacral"][:, 2].min(), SV["sacral"][:, 2].max())
yo_g = np.full(len(G), np.nan); sy_g = gsx.copy()
Xb = np.abs(B[:, 0] - cxb)
for i, (z, zb_) in enumerate(zip(G, GZ)):
    q = TV[np.abs(TV[:, 2] - z) < 0.006]; qb = q[np.abs(q[:, 0] - cxs) < 0.03]; qf = q[np.abs(q[:, 0] - cxs) < 0.06]
    m = np.abs(B[:, 2] - zb_) < 0.005; bb = B[m & (Xb < 0.015)]; bf = B[m & (Xb < 0.03)]
    if len(qb) < 3 or len(bb) < 3: continue
    back_s, front_s = qb[:, 1].max(), qf[:, 1].min(); back_b, front_b = bb[:, 1].max(), bf[:, 1].min()
    mg = 0.012 if z < z_t1 else 0.026
    if back_s - front_s > 0.03: sy_g[i] = min(gsx[i], (back_b - mg - front_b - 0.010) / (back_s - front_s))
    yo_g[i] = back_b - mg - sy_g[i] * back_s
ok = ~np.isnan(yo_g); yo_g = np.interp(G, G[ok], yo_g[ok])
pel = G <= z_cr; sac = (G >= z_sac[0]) & (G <= z_sac[1])
yo_g[pel] = yo_g[sac].min(); sy_g[pel] = sp
c1_yo = c1_b[1] - s_h * y_c1; topm = G >= z_c1 - 0.01; yo_g[topm] = c1_yo; sy_g[topm] = s_h
def smooth(v, n=13):
    pad = np.r_[np.full(n, v[0]), v, np.full(n, v[-1])]; return np.convolve(pad, np.ones(n) / n, "same")[n:-n]
keep = pel | topm; ys, ss = smooth(yo_g), smooth(sy_g)
yo_g = np.where(keep, yo_g, ys); sy_g = np.where(keep, sy_g, ss)
print(f"trunk depth scale {sy_g.min():.3f}..{sy_g.max():.3f}; shift {yo_g.min():.3f}..{yo_g.max():.3f}")
def T_trunk(X):
    z = X[:, 2]; sx = np.interp(z, ZS[1:], SX)
    return np.c_[cxb + sx * (X[:, 0] - cxs), np.interp(z, G, yo_g) + np.interp(z, G, sy_g) * X[:, 1], zmap(z)]

NEW = {}
for k in SV:
    if k == "skull": NEW[k] = T_skull(SV[k])
    elif k in TRUNK: NEW[k] = T_trunk(SV[k])

# ---------- arms and legs, joint to joint ----------
marks = []
for sd in "LR":
    s = 1 if sd == "L" else -1; sk = SL[sd]; bd = LM[sd]
    S1 = T_trunk(sk["S"][None])[0]; H1 = T_trunk(sk["H"][None])[0]
    # Elbow: the point on the body's arm line that keeps the skeleton's own upper-arm to forearm ratio.
    line = bd["line"].copy(); line[0] = S1; W1 = line[-1]
    r = np.linalg.norm(sk["E"] - sk["S"]) / np.linalg.norm(sk["W"] - sk["E"])
    dense = np.concatenate([np.linspace(line[i], line[i + 1], 12, endpoint=False) for i in range(len(line) - 1)] + [line[-1:]])
    rr = np.linalg.norm(dense - S1, axis=1) / np.maximum(np.linalg.norm(dense - W1, axis=1), 1e-6)
    E1 = dense[int(np.argmin(np.abs(rr - r)))]
    Th, s1 = simil(sk["S"], sk["E"], S1, E1); Tf, s2 = simil(sk["E"], sk["W"], E1, W1)
    hand_dir = bd["tip"] - W1; F1 = bd["tip"] - 0.007 * hand_dir / np.linalg.norm(hand_dir)
    def roll(R, sk=sk, bd=bd, W1=W1, F1=F1):
        axn = (bd["palm_c"] - W1) / np.linalg.norm(bd["palm_c"] - W1); k1 = R @ sk["knuck"]; k1 -= (k1 @ axn) * axn; k1 /= np.linalg.norm(k1)
        pb = bd["palm"] - (bd["palm"] @ axn) * axn; pb /= np.linalg.norm(pb)
        if pb @ k1 < 0: pb = -pb
        ang = math.atan2(np.cross(k1, pb) @ axn, k1 @ pb); print(f"  hand {sd} roll {math.degrees(ang):.1f} deg"); return rot_axis(axn, ang)
    mc = np.concatenate([SV[f"metacarpal.{f}.{sd}"] for f in FINGERS[1:]]); Pm = mc.mean(0)          # middle of the palm bones
    Pm1 = W1 + s2 * np.linalg.norm(Pm - sk["W"]) * (bd["palm_c"] - W1) / np.linalg.norm(bd["palm_c"] - W1)
    Tha, s3 = simil(sk["W"], Pm, W1, Pm1, roll)
    # Foot: lay it along the body's foot, heel to toe.
    fk = [k for k in SV if k.endswith("." + sd) and (k.startswith("foot_") or k.startswith("metatarsal") or (k.split(".")[0] in ("proximal", "middle", "distal") and k.split(".")[1].isdigit()))]
    FB = np.concatenate([SV[k] for k in fk]); fc = FB[:, :2].mean(0); fa = np.linalg.svd(FB[:, :2] - fc, full_matrices=False)[2][0]
    if fa[1] > 0: fa = -fa
    fn = np.array([-fa[1], fa[0]]); ft = (FB[:, :2] - fc) @ fa; fp = (FB[:, :2] - fc) @ fn; bf = bd["foot"]
    sf = (bf["toe"] - bf["heel"] - 0.020) / (ft.max() - ft.min()); zmin = FB[:, 2].min()
    def T_foot(X, fc=fc, fa=fa, fn=fn, ft=ft, fp=fp, bf=bf, sf=sf, zmin=zmin):
        t = (X[:, :2] - fc) @ fa - (ft.min() + ft.max()) / 2; p = (X[:, :2] - fc) @ fn - (fp.min() + fp.max()) / 2
        xy = bf["c"] + np.outer((bf["heel"] + bf["toe"]) / 2 + 0.004 + sf * t, bf["a"]) + np.outer(bf["mid"] + sf * p, bf["n"])
        return np.c_[xy, floor + 0.008 + sf * (X[:, 2] - zmin)]
    A1 = T_foot(sk["A"][None])[0]; legc = bd["leg"](A1[2] + 0.03)
    print(f"  ankle {sd}: from the foot {np.round(A1, 3)} vs leg centre {np.round(legc[:2], 3)}")
    A1[:2] = (A1[:2] + legc[:2]) / 2
    r = np.linalg.norm(sk["K"] - sk["H"]) / np.linalg.norm(sk["A"] - sk["K"])
    zs_ = np.linspace(A1[2] + 0.15, min(H1[2] - 0.15, crotch - 0.03), 400); pts = np.array([bd["leg"](z) for z in zs_])
    rr = np.linalg.norm(pts - H1, axis=1) / np.linalg.norm(pts - A1, axis=1); K1 = pts[int(np.argmin(np.abs(rr - r)))]
    Tfe, s4 = simil(sk["H"], sk["K"], H1, K1); Tti, s5 = simil(sk["K"], sk["A"], K1, A1)
    print(f"  {sd}: upper arm x{s1:.3f} forearm x{s2:.3f} hand x{s3:.3f} thigh x{s4:.3f} shin x{s5:.3f} foot x{sf:.3f}; knee at {(K1[2] - floor) / Hb:.3f} H, elbow {np.round(E1, 3)}")
    for k in SV:
        if not k.endswith("." + sd): continue
        b0 = k.split(".")[0]; b1 = k.split(".")[1]
        if k in fk: NEW[k] = T_foot(SV[k])
        elif b0 == "arm_humerus": NEW[k] = Th(SV[k])
        elif b0 in ("arm_radius", "arm_ulna"): NEW[k] = Tf(SV[k])
        elif b0 in ("hand_center", "metacarpal") or b1 in FINGERS: NEW[k] = Tha(SV[k])
        elif b0 == "leg_femur": NEW[k] = Tfe(SV[k])
        elif b0 in ("leg_tibula", "leg_fibula", "leg_patella"): NEW[k] = Tti(SV[k])
    marks += [S1, E1, W1, F1, H1, K1, A1]
# ---------- hands and toes: settle each one inside the body's own fingers ----------
def chain_pose(segs, th, e1, e2):
    """Bend a chain of bones: th = flex, spread, twist at its root, curl at the next joints, length."""
    flex, spread, twist, curl, scale = th
    d = segs[-1].mean(0) - segs[0].mean(0); d /= np.linalg.norm(d)
    def prox(P): t = P @ d; return P[t <= t.min() + 0.004].mean(0)
    J = [prox(P) for P in segs]
    R = rot_axis(d, twist) @ rot_axis(e2, spread) @ rot_axis(e1, flex); out = [J[0] + scale * (P - J[0]) @ R.T for P in segs]
    J = [J[0] + scale * (j - J[0]) @ R.T for j in J]; ax1 = R @ e1
    for i in range(1, len(segs)):
        Rc = rot_axis(ax1, curl * (1.0 if i == 1 else 0.7))
        for j in range(i, len(segs)):
            out[j] = J[i] + (out[j] - J[i]) @ Rc.T
            if j > i: J[j] = J[i] + (J[j] - J[i]) @ Rc.T
        ax1 = ax1
    return out
def chain_cost(out):
    c = 0.0
    for P in out:
        step = max(1, len(P) // 40); d = np.array([signed(p) for p in P[::step]]) + 0.0025
        c += (np.maximum(d, 0) ** 2).mean() * 1e6 - 0.15 * np.minimum(-d, 0.006).mean() * 1e3
    last = out[-1]; dr = last.mean(0) - out[max(0, len(out) - 2)].mean(0) if len(out) > 1 else last.mean(0) - out[0].mean(0)
    dr = out[-1].mean(0) - out[0].mean(0) if np.linalg.norm(dr) < 1e-6 else dr; dr /= np.linalg.norm(dr)
    tipp = last[int(np.argmax(last @ dr))]; hit = bvh.ray_cast(Vector(tipp - 0.003 * dr), Vector(dr))
    c += 60.0 if hit[0] is None or signed(tipp) > 0 else ((hit[3] - 0.003 - 0.004) * 1e3) ** 2 * 0.5
    return c
def settle(keys, e1, e2, free=(1, 1, 0, 1, 1), label=""):
    segs = [NEW[k] for k in keys]; th = np.array([0, 0, 0, 0, 1.0]); steps = np.array([0.14, 0.14, 0.14, 0.14, 0.05]) * np.array(free)
    best = chain_cost(chain_pose(segs, th, e1, e2)); first = best
    for _ in range(6):
        for i in range(5):
            if not steps[i]: continue
            for _ in range(6):
                moved = False
                for sg in (1, -1):
                    t2 = th.copy(); t2[i] += sg * steps[i]
                    if i == 4 and not 0.85 <= t2[4] <= 1.15: continue
                    if i < 4 and abs(t2[i]) > 1.2: continue
                    c = chain_cost(chain_pose(segs, t2, e1, e2))
                    if c < best - 1e-6: best, th, moved = c, t2, True; break
                if not moved: break
        steps = steps / 2
    for k, P in zip(keys, chain_pose(segs, th, e1, e2)): NEW[k] = P
    return first, best
def has(k): return k in NEW
for sd in "LR":
    hand = [k for k in NEW if k.endswith("." + sd) and (k.split(".")[0] in ("hand_center", "metacarpal") or k.split(".")[1] in FINGERS)]
    Wp = NEW[f"hand_center.{sd}"].mean(0); tipp = NEW[f"distal.middle.{sd}"].mean(0); hd = (tipp - Wp) / np.linalg.norm(tipp - Wp)
    kn = NEW[f"metacarpal.index.{sd}"].mean(0) - NEW[f"metacarpal.little.{sd}"].mean(0); kn -= (kn @ hd) * hd; kn /= np.linalg.norm(kn); pn = np.cross(hd, kn)
    # The whole hand first (turning about the wrist), then each finger.
    palmk = [f"hand_center.{sd}"] + [f"metacarpal.{f}.{sd}" for f in FINGERS[1:]]
    order = palmk + [k for k in hand if k not in palmk]; npalm = sum(len(NEW[k]) for k in palmk)
    blob = np.concatenate([NEW[k] for k in order]); sizes = [len(NEW[k]) for k in order]
    wr = NEW[f"hand_center.{sd}"]; t = wr @ hd; pivot = wr[t <= t.min() + 0.004].mean(0)
    def hand_cost(th):
        R = rot_axis(hd, th[2]) @ rot_axis(pn, th[1]) @ rot_axis(kn, th[0]); P = pivot + th[3] * (blob - pivot) @ R.T
        Q = P[:npalm]; d = np.array([signed(p) for p in Q[::max(1, len(Q) // 400)]]) + 0.003
        return (np.maximum(d, 0) ** 2).mean() * 1e6 - 0.15 * np.minimum(-d, 0.006).mean() * 1e3, P
    th = np.array([0, 0, 0, 1.0]); best, _ = hand_cost(th); first = best; steps = np.array([0.16, 0.16, 0.3, 0.0])
    for _ in range(7):
        for i in range(4):
            for _ in range(8 if steps[i] else 0):
                moved = False
                for sg in (1, -1):
                    t2 = th.copy(); t2[i] += sg * steps[i]
                    c, _ = hand_cost(t2)
                    if c < best - 1e-6: best, th, moved = c, t2, True; break
                if not moved: break
        steps = steps / 2
    _, P = hand_cost(th); o = 0
    for k, n in zip(order, sizes): NEW[k] = P[o:o + n]; o += n
    R = rot_axis(hd, th[2]) @ rot_axis(pn, th[1]) @ rot_axis(kn, th[0]); kn2, pn2 = R @ kn, R @ pn
    print(f"  hand {sd}: turned {np.round(np.degrees(th[:3]), 1)} deg, x{th[3]:.3f}, cost {first:.1f} -> {best:.1f}")
    for f in FINGERS:
        keys = [k for k in ([f"metacarpal.{f}.{sd}"] if f == "thumb" else []) + [f"proximal.{f}.{sd}", f"middle.{f}.{sd}", f"distal.{f}.{sd}"] if has(k)]
        c0, c1_ = settle(keys, kn2, pn2, free=(1, 1, 1 if f == "thumb" else 0, 1, 1)); print(f"    {f}: {c0:.1f} -> {c1_:.1f}")
    for n in "12345":
        keys = [k for k in (f"proximal.{n}.{sd}", f"middle.{n}.{sd}", f"distal.{n}.{sd}") if has(k)]
        fa3 = NEW[keys[-1]].mean(0) - NEW[keys[0]].mean(0); fa3 /= np.linalg.norm(fa3); side_ax = np.cross(fa3, [0, 0, 1]); side_ax /= np.linalg.norm(side_ax)
        settle(keys, side_ax, np.array([0, 0, 1.0]), free=(1, 1, 0, 1, 1))

# Last, anything still touching the skin (a toe tip, the point of the elbow) is eased just under it.
eased = 0
for k, P in NEW.items():
    if k == "skull": continue                                 # the body's mouth is hollow, so "inside" isn't meaningful there
    for i, pnt in enumerate(P):
        loc, nrm, _, d = bvh.find_nearest(Vector(pnt))
        if d < 0.0015 or (Vector(pnt) - loc).dot(nrm) > 0:
            P[i] = np.array(loc) - 0.0015 * np.array(nrm); eased += 1
print(f"eased {eased} points under the skin, of {sum(len(P) for P in NEW.values())}")
missing = [k for k in SV if k not in NEW]; print("unplaced bones:", missing)
for k, P in NEW.items(): setV(k, P)

# ---------- check: how much bone ends up outside the skin ----------
rows = []
for k, P in NEW.items():
    step = max(1, len(P) // 400); d = np.array([signed(p) for p in P[::step]])
    rows.append((float((d > 0).mean()), float(d.max()), k))
tot_out = sum(r[0] > 0 for r in rows)
print(f"CHECK bones with any point outside the skin: {tot_out} of {len(rows)}")
for fr, mx, k in sorted(rows, reverse=True)[:25]:
    if fr > 0: print(f"   {k:28s} outside {fr * 100:5.1f}%  by up to {mx * 1000:5.1f} mm")
zc = lambda k: (NEW[k][:, 2].min(), NEW[k][:, 2].max())
ortho = Hb + 0.08; ytop = top + 0.04
fr = lambda z: (ytop - z) / ortho * 100
print(f"BANDS (% of image height): skull {fr(zc('skull')[1]):.1f}..{fr(zc('skull')[0]):.1f}  C1 top {fr(zc('spine_cervical_c1')[1]):.1f}  C7 bottom {fr(zc('spine_cervical_c7')[0]):.1f}  T1 bottom {fr(zc('spine_thoracic_t1')[0]):.1f} clavicle {fr(zc('clavicle.L')[1]):.1f}..{fr(zc('clavicle.L')[0]):.1f}")

# ---------- where each bone lies in the front view: the page's body areas are drawn from these ----------
_wf = ortho * W / H
def _box(P):
    xs = (P[:, 0] - (cxb - _wf / 2)) / _wf * 100; ys = (ytop - P[:, 2]) / ortho * 100
    return [round(float(xs.min()), 2), round(float(xs.max()), 2), round(float(ys.min()), 2), round(float(ys.max()), 2)]
def _ends(P, part=0.14):
    z0, z1 = P[:, 2].min(), P[:, 2].max(); cut = (z1 - z0) * part
    return {"box": _box(P), "top": _box(P[P[:, 2] >= z1 - cut]), "bottom": _box(P[P[:, 2] <= z0 + cut])}
_ext = {k: _ends(P) for k, P in NEW.items()}
_ext["_body"] = {"box": _box(B)}
# the body's outline, row by row: its left and right edge at each 1% of the image's height (the arms count)
_rows = {}
_yb = (ytop - B[:, 2]) / ortho * 100; _xb = (B[:, 0] - (cxb - _wf / 2)) / _wf * 100
for _r in range(0, 100):
    _m = (_yb >= _r) & (_yb < _r + 1)
    if _m.any(): _rows[_r] = [round(float(_xb[_m].min()), 2), round(float(_xb[_m].max()), 2)]
_ext["_rows"] = _rows
with open(f"{out}/{prefix}-bones.json", "w") as _f:
    json.dump(_ext, _f, indent=0, sort_keys=True)
print("WROTE", f"{out}/{prefix}-bones.json", len(_ext))

# ---------- look and render ----------
skel_objs = list(bones.values())
def mat(name):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear(); return m, nt
def principled(name, color, rough=0.6):
    m, nt = mat(name); o = nt.nodes.new("ShaderNodeOutputMaterial"); p = nt.nodes.new("ShaderNodeBsdfPrincipled")
    p.inputs["Base Color"].default_value = (*color, 1); p.inputs["Roughness"].default_value = rough
    nt.links.new(p.outputs[0], o.inputs[0]); return m
def emit(name, color):
    m, nt = mat(name); o = nt.nodes.new("ShaderNodeOutputMaterial"); p = nt.nodes.new("ShaderNodeEmission")
    p.inputs["Color"].default_value = (*color, 1); nt.links.new(p.outputs[0], o.inputs[0]); return m
def ghost(name, color, power, edge=1.0, core=0.04, blend=0.35):
    m, nt = mat(name)
    o = nt.nodes.new("ShaderNodeOutputMaterial"); mix = nt.nodes.new("ShaderNodeMixShader")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent"); em = nt.nodes.new("ShaderNodeEmission")
    lw = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = blend
    ramp = nt.nodes.new("ShaderNodeMath"); ramp.operation = "POWER"; ramp.inputs[1].default_value = power
    mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY_ADD"; mul.inputs[1].default_value = edge; mul.inputs[2].default_value = core
    em.inputs["Color"].default_value = (*color, 1); em.inputs["Strength"].default_value = 1.0
    nt.links.new(lw.outputs["Facing"], ramp.inputs[0]); nt.links.new(ramp.outputs[0], mul.inputs[0])
    nt.links.new(mul.outputs[0], mix.inputs[0]); nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], o.inputs[0]); return m
def assign(objs, m):
    for o in objs: o.data.materials.clear(); o.data.materials.append(m)
for o in body_objs:
    if "eye" in o.name: o.hide_render = True
    for m in o.modifiers:
        if m.type == "MULTIRES": m.levels = min(2, m.total_levels)
for o in skel_objs:
    for p in o.data.polygons: p.use_smooth = True

cam = bpy.data.cameras.new("cam"); cam.type = "ORTHO"; co_ = bpy.data.objects.new("cam", cam); sc.collection.objects.link(co_); sc.camera = co_
cam.ortho_scale = ortho; cam.clip_end = 30; cam.sensor_fit = "VERTICAL"
sc.render.resolution_x, sc.render.resolution_y = W, H
cx = cxb; mid = floor + Hb / 2
def area(loc, size, power):
    l = bpy.data.lights.new("l", "AREA"); l.size = size; l.energy = power
    o = bpy.data.objects.new("l", l); sc.collection.objects.link(o); o.location = loc
    d = Vector((cx, 0, floor + Hb * 0.55)) - Vector(loc); o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler(); return o
lights = [area((cx - 2.0, -3.0, 2.8), 2.2, 150), area((cx + 2.6, -2.2, 1.0), 3.0, 34), area((cx + 1.6, 2.2, 2.4), 2.0, 60), area((cx, -4.0, 0.9), 4.0, 22)]
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.012, 0.015, 1)
sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = SPP; sc.cycles.use_denoising = True
sc.cycles.max_bounces = 12; sc.cycles.transparent_max_bounces = 24; sc.render.film_transparent = True
sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "RGBA"; sc.render.image_settings.color_depth = "8"
sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"
dots = []
hl = (LM["L"]["wrist"] + LM["L"]["tip"]) / 2
VIEW = {"front": ((cx, -6, mid), 0, ortho, (W, H)), "side": ((cx + 6, 0, mid), 1, ortho, (W, H)),
        "head": ((cx, -6, top - 0.15), 0, 0.42, (W, W)), "headside": ((cx + 6, 0.0, top - 0.15), 1, 0.42, (W, W)),
        "hand": ((hl[0], -6, hl[2]), 0, 0.30, (W, W)), "handside": ((cx + 6, hl[1], hl[2]), 1, 0.30, (W, W)),
        "chest": ((cx, -6, floor + 0.72 * Hb), 0, 0.62, (W, W)), "feet": ((cx, -6, floor + 0.09), 0, 0.5, (W, W))}
for view in views:
    if view == "none": continue
    loc, sidev, scale, res = VIEW[view]; co_.location = loc; co_.rotation_euler = (math.pi / 2, 0, math.pi / 2 if sidev else 0)
    cam.ortho_scale = scale; sc.render.resolution_x, sc.render.resolution_y = res
    for style in styles:
        for d in dots: bpy.data.objects.remove(d)
        dots = []
        if style == "base":
            assign([body], ghost("shell", (0.42, 0.46, 0.56), 2.4, 0.42, 0.018)); assign(skel_objs, principled("bone", (0.15, 0.16, 0.185), 0.62))
        else:
            assign([body], ghost("shell", (0.8, 0.84, 0.95), 2.2, 0.75, 0.05)); assign(skel_objs, principled("bone", (0.9, 0.87, 0.8), 0.5))
        for o in body_objs:
            if "eye" in o.name: o.hide_render = style != "debug"; assign([o], emit("eye", (0.1, 0.4, 1)))
        if style == "debug":
            red = emit("mark", (1, 0.05, 0.05))
            for p in marks:
                bpy.ops.mesh.primitive_uv_sphere_add(radius=0.009 if view in ("front", "side") else 0.003, location=(cx + 0.7, p[1], p[2]) if sidev else (p[0], -0.7, p[2]))
                d = bpy.context.active_object; d.data.materials.append(red); dots.append(d)
        sc.render.filepath = f"{out}/{prefix}-{style}{'' if view == 'front' else '-' + view}.png"
        bpy.ops.render.render(write_still=True); print("WROTE", sc.render.filepath)
