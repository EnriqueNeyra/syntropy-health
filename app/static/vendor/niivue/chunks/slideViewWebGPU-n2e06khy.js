import{$n as e,$t as t,A as n,An as r,B as i,Bi as a,C as o,Ci as s,Ct as c,D as l,Dt as u,E as d,Et as f,F as p,G as m,Hi as h,I as g,In as _,J as v,Jt as y,L as b,Li as x,M as S,Mi as C,Mn as w,Mt as T,N as E,Nn as ee,O as te,On as ne,P as D,Pi as O,Pn as k,Qn as A,Qt as re,R as ie,Ri as j,S as M,St as N,T as P,Ti as F,U as I,Ut as ae,V as oe,Vi as se,Wt as ce,X as le,Xr as ue,Y as de,_ as fe,_i as pe,_t as me,a as he,ar as ge,at as _e,b as ve,bn as ye,c as be,d as xe,dn as Se,en as Ce,er as we,f as Te,gi as Ee,h as De,hi as Oe,i as ke,in as Ae,ir as je,j as Me,ji as Ne,jn as Pe,jr as Fe,k as Ie,l as Le,nn as Re,nr as ze,o as Be,or as Ve,ot as L,p as He,q as Ue,rn as We,rr as Ge,s as Ke,st as qe,tn as Je,tr as Ye,u as Xe,v as Ze,vi as Qe,vt as $e,w as et,x as tt,xt as nt,y as rt,yi as it,yt as at,z as ot,zi as st}from"./core-p0jH5Uv8.js";import{_ as ct,h as lt,p as ut,t as dt,u as ft}from"./fonts-CCe63nPV.js";var pt=class{constructor(e){this.view=e,this.targetOverride=null,this._offscreen=null,this._guard=new l(e,()=>!e.isBusy&&e.fontRenderer.isReady,`renderAndFlush: view not ready (isBusy or font atlas not loaded)`)}async renderAndFlush(){let e=this.view;await this._guard.run(`renderAndFlush`,async()=>{e.render(),e.device&&await e.device.queue.onSubmittedWorkDone()})}async renderAndFlushOffscreen(){let e=this.view,t=e.device;t&&await this._guard.run(`renderAndFlushOffscreen`,async()=>{let n=e.boundsWidth,r=e.boundsHeight;this._offscreen&&this._offscreen.width===n&&this._offscreen.height===r||(this._offscreen?.destroy(),this._offscreen=t.createTexture({size:{width:n,height:r},format:e.preferredCanvasFormat,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC}));let i=e.suppressSubCanvasBounds();this.targetOverride=this._offscreen;try{e.render(),await t.queue.onSubmittedWorkDone()}finally{this.targetOverride=null,i()}})}destroy(){this._guard.disposed=!0,this._offscreen&&this._offscreen.destroy(),this._offscreen=null,this.targetOverride=null}},mt=24;function ht(e){return Math.min(e.maxStorageBufferBindingSize,e.maxBufferSize)}function gt(e){return Math.floor(Math.sqrt(ht(e)/mt))}var _t=`
override COLOR_BLEND: u32 = 0u;
struct Slab { z0: u32, zCount: u32 }
@group(0) @binding(0) var<storage, read_write> accum: array<f32>;
@group(0) @binding(1) var<uniform> slab: Slab;
@group(1) @binding(0) var overlay: texture_3d<f32>;
@group(1) @binding(1) var<uniform> weight: f32;

@compute @workgroup_size(8, 8, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
    let dims = textureDimensions(overlay);
    if (gid.x >= dims.x || gid.y >= dims.y || gid.z >= slab.zCount) { return; }
    let rgba = textureLoad(overlay, vec3i(vec3u(gid.xy, gid.z + slab.z0)), 0);
    let a = rgba.a * weight;
    if (a <= 0.0) { return; }
    let k = (gid.x + gid.y * dims.x + gid.z * dims.x * dims.y) * 6u;
    if (COLOR_BLEND == ${P.OVERLAY_COLOR_MAX}u) {
        accum[k] = max(accum[k], rgba.r * a);
        accum[k + 1u] = max(accum[k + 1u], rgba.g * a);
        accum[k + 2u] = max(accum[k + 2u], rgba.b * a);
    } else {
        let keep = select(1.0, 1.0 - a, COLOR_BLEND == ${P.OVERLAY_COLOR_OVER}u);
        accum[k] = accum[k] * keep + rgba.r * a;
        accum[k + 1u] = accum[k + 1u] * keep + rgba.g * a;
        accum[k + 2u] = accum[k + 2u] * keep + rgba.b * a;
    }
    accum[k + 3u] += a;
    accum[k + 4u] = max(accum[k + 4u], a);
    let u = accum[k + 5u];
    accum[k + 5u] = u + a - u * a;
}
`,vt=`
fn resolveBlend(p: vec3f, sum: f32, m: f32, u: f32) -> vec4f {
    if (sum <= 0.0) { return vec4f(0.0); }
    let a = select(select(m, min(sum, 1.0), ALPHA_BLEND == ${P.OVERLAY_ALPHA_ADDITIVE}u), u, ALPHA_BLEND == ${P.OVERLAY_ALPHA_UNION}u);
    let norm = select(select(a, sum, COLOR_BLEND == ${P.OVERLAY_COLOR_MEAN}u), u, COLOR_BLEND == ${P.OVERLAY_COLOR_OVER}u);
    return vec4f(clamp(p / norm, vec3f(0.0), vec3f(1.0)), a);
}
`,yt=`
override ALPHA_BLEND: u32 = 0u;
override COLOR_BLEND: u32 = 0u;
struct Slab { z0: u32, zCount: u32 }
@group(0) @binding(0) var<storage, read_write> accum: array<f32>;
@group(0) @binding(1) var<uniform> slab: Slab;
@group(1) @binding(0) var output: texture_storage_3d<rgba8unorm, write>;
${vt}
@compute @workgroup_size(8, 8, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
    let dims = textureDimensions(output);
    if (gid.x >= dims.x || gid.y >= dims.y || gid.z >= slab.zCount) { return; }
    let pos = vec3i(vec3u(gid.xy, gid.z + slab.z0));
    let k = (gid.x + gid.y * dims.x + gid.z * dims.x * dims.y) * 6u;
    textureStore(
      output,
      pos,
      resolveBlend(vec3f(accum[k], accum[k + 1u], accum[k + 2u]), accum[k + 3u], accum[k + 4u], accum[k + 5u]),
    );
}
`,bt=/* @__PURE__ */ new WeakMap;function xt(e,t){return e!==Ne.ADDITIVE&&e!==Ne.UNION&&(e=Ne.MAX),t!==C.MEAN&&t!==C.OVER&&t!==C.MAX&&(t=C.ADDITIVE),[e,t]}function St(e){let t=bt.get(e);if(!t){let n=GPUShaderStage.COMPUTE;t={layoutAccum:e.createBindGroupLayout({entries:[{binding:0,visibility:n,buffer:{type:`storage`}},{binding:1,visibility:n,buffer:{type:`uniform`}}]}),layoutOverlay:e.createBindGroupLayout({entries:[{binding:0,visibility:n,texture:{sampleType:`float`,viewDimension:`3d`}},{binding:1,visibility:n,buffer:{type:`uniform`}}]}),layoutOutput:e.createBindGroupLayout({entries:[{binding:0,visibility:n,storageTexture:{format:`rgba8unorm`,viewDimension:`3d`}}]}),layoutFused:e.createBindGroupLayout({entries:[{binding:0,visibility:n,storageTexture:{format:`rgba8unorm`,viewDimension:`3d`}},{binding:1,visibility:n,buffer:{type:`uniform`}},...Array.from({length:R},(e,t)=>({binding:t+2,visibility:n,texture:{sampleType:`float`,viewDimension:`3d`}}))]}),accumModule:e.createShaderModule({code:_t}),normModule:e.createShaderModule({code:yt}),fusedModule:e.createShaderModule({code:wt}),accumPipelines:/* @__PURE__ */ new Map,normPipelines:/* @__PURE__ */ new Map,fusedPipelines:/* @__PURE__ */ new Map},bt.set(e,t)}return t}function Ct(e,t,n){let r=St(e),i=r.accumPipelines.get(n);i||(i=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[r.layoutAccum,r.layoutOverlay]}),compute:{module:r.accumModule,entryPoint:`main`,constants:{COLOR_BLEND:n}}}),r.accumPipelines.set(n,i));let a=t*4+n,o=r.normPipelines.get(a);return o||(o=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[r.layoutAccum,r.layoutOutput]}),compute:{module:r.normModule,entryPoint:`main`,constants:{ALPHA_BLEND:t,COLOR_BLEND:n}}}),r.normPipelines.set(a,o)),{...r,accumPipeline:i,normPipeline:o}}var R=8,wt=`
override ALPHA_BLEND: u32 = 0u;
override COLOR_BLEND: u32 = 0u;
struct Params { w: array<vec4f, 2>, count: u32 }
@group(0) @binding(0) var output: texture_storage_3d<rgba8unorm, write>;
@group(0) @binding(1) var<uniform> p: Params;
${Array.from({length:R},(e,t)=>`@group(0) @binding(${t+2}) var o${t}: texture_3d<f32>;`).join(`
`)}
var<private> P: vec3f;
var<private> S: vec3f; // alpha sum, max, union
${vt}
fn add(c: vec4f, w: f32) {
    let a = c.a * w;
    if (a <= 0.0) { return; }
    if (COLOR_BLEND == ${P.OVERLAY_COLOR_MAX}u) {
        P = max(P, c.rgb * a);
    } else {
        P = P * select(1.0, 1.0 - a, COLOR_BLEND == ${P.OVERLAY_COLOR_OVER}u) + c.rgb * a;
    }
    S = vec3f(S.x + a, max(S.y, a), S.z + a - S.z * a);
}
@compute @workgroup_size(8, 8, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
    let dims = textureDimensions(output);
    if (any(gid >= dims)) { return; }
    let v = vec3i(gid);
    P = vec3f(0.0);
    S = vec3f(0.0);
${Array.from({length:R},(e,t)=>`    if (p.count > ${t}u) { add(textureLoad(o${t}, v, 0), p.w[${t>>2}][${t&3}]); }`).join(`
`)}
    textureStore(output, v, resolveBlend(P, S.x, S.y, S.z));
}
`;function Tt(e,t,n,r,i,a){let o=St(e),s=r*4+i,c=o.fusedPipelines.get(s);c||(c=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[o.layoutFused]}),compute:{module:o.fusedModule,entryPoint:`main`,constants:{ALPHA_BLEND:r,COLOR_BLEND:i}}}),o.fusedPipelines.set(s,c));let l=e.createTexture({size:n,format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING|GPUTextureUsage.COPY_SRC}),u=/* @__PURE__ */ new ArrayBuffer(48);new Float32Array(u,0,R).fill(1).set(a.slice(0,R)),new Uint32Array(u,32,1)[0]=t.length;let d=e.createBuffer({size:u.byteLength,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});e.queue.writeBuffer(d,0,u);let f=e.createBindGroup({layout:o.layoutFused,entries:[{binding:0,resource:l.createView()},{binding:1,resource:{buffer:d}},...Array.from({length:R},(e,n)=>({binding:n+2,resource:(t[n]??t[0]).createView()}))]}),p=e.createCommandEncoder(),m=p.beginComputePass();return m.setPipeline(c),m.setBindGroup(0,f),m.dispatchWorkgroups(Math.ceil(n[0]/8),Math.ceil(n[1]/8),Math.ceil(n[2]/4)),m.end(),e.queue.submit([p.finish()]),d.destroy(),l}async function Et(e,t,n,r,i,a=[]){if([r,i]=xt(r,i),t.length<=R)return Tt(e,t,n,r,i,a);let[o,s,c]=n,l=Ct(e,r,i),u=e.createTexture({size:n,format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING|GPUTextureUsage.COPY_SRC}),d=e.createBindGroup({layout:l.layoutOutput,entries:[{binding:0,resource:u.createView()}]}),f=e.limits.minUniformBufferOffsetAlignment,p=e.createBuffer({size:f*Math.max(1,t.length),usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),m=new Float32Array(f/4*t.length);t.forEach((e,t)=>{m[t*f/4]=a[t]??1}),e.queue.writeBuffer(p,0,m);let h=t.map((t,n)=>e.createBindGroup({layout:l.layoutOverlay,entries:[{binding:0,resource:t.createView()},{binding:1,resource:{buffer:p,offset:n*f,size:16}}]})),g=o*s*mt,_=ht(e.limits),v=Math.max(1,Math.min(c,Math.floor(_/g))),y=e.createBuffer({size:g*v,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST}),b=e.createBuffer({size:8,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),x=e.createBindGroup({layout:l.layoutAccum,entries:[{binding:0,resource:{buffer:y}},{binding:1,resource:{buffer:b}}]}),S=Math.ceil(o/8),C=Math.ceil(s/8);for(let t=0;t<c;t+=v){let n=Math.min(v,c-t),r=Math.ceil(n/4);e.queue.writeBuffer(b,0,new Uint32Array([t,n]));let i=e.createCommandEncoder();t>0&&i.clearBuffer(y);for(let e of h){let t=i.beginComputePass();t.setPipeline(l.accumPipeline),t.setBindGroup(0,x),t.setBindGroup(1,e),t.dispatchWorkgroups(S,C,r),t.end()}let a=i.beginComputePass();a.setPipeline(l.normPipeline),a.setBindGroup(0,x),a.setBindGroup(1,d),a.dispatchWorkgroups(S,C,r),a.end(),e.queue.submit([i.finish()])}return y.destroy(),b.destroy(),p.destroy(),u}function Dt(e){bt.delete(e)}var Ot=`// Box edges in world mm, projected per render tile (mirrors gl/boxLineShader.ts).
struct TileUniforms {
    mvp: mat4x4f,
    tileSize: vec2f,
};

// Scalar fields keep the 48-byte layout packBoxEdges writes (a vec3f would
// align to 16).
struct Edge {
    ax: f32, ay: f32, az: f32,
    bx: f32, by: f32, bz: f32,
    thickness: f32,
    _pad: f32,
    color: vec4f,
};

@group(0) @binding(0) var<uniform> u: TileUniforms;
@group(0) @binding(1) var<storage, read> edges: array<Edge>;

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) color: vec4f,
};

@vertex
fn vertex_main(
    @builtin(vertex_index) vIdx: u32,
    @builtin(instance_index) iIdx: u32
) -> VertexOutput {
    let e = edges[iIdx];
    var out: VertexOutput;
    out.color = e.color;
    let a = u.mvp * vec4f(e.ax, e.ay, e.az, 1.0);
    let b = u.mvp * vec4f(e.bx, e.by, e.bz, 1.0);
    // An edge with a corner at or behind the camera is dropped.
    if (a.w <= 1e-6 || b.w <= 1e-6) {
        out.position = vec4f(2.0, 2.0, 0.0, 1.0);
        return out;
    }
    // Thickness is in pixels: expand the quad in tile pixel space.
    let pa = (a.xy / a.w * 0.5 + 0.5) * u.tileSize;
    let delta = (b.xy / b.w * 0.5 + 0.5) * u.tileSize - pa;
    let perp = vec2f(-delta.y, delta.x) / max(length(delta), 1e-6);
    let side = select(-0.5, 0.5, vIdx % 2u == 0u);
    let along = select(vec2f(0.0), delta, vIdx >= 2u);
    let pixelPos = pa + perp * (side * e.thickness) + along;
    out.position = vec4f(pixelPos / u.tileSize * 2.0 - 1.0, 0.0, 1.0);
    return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
    return in.color;
}
`,kt={color:{srcFactor:`src-alpha`,dstFactor:`one-minus-src-alpha`},alpha:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`}};function z(e=`depth24plus`){return{depthWriteEnabled:!1,depthCompare:`always`,format:e}}function B(e,t){return e.createBuffer({size:t,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST})}function V(e){return e.createSampler({magFilter:`linear`,minFilter:`linear`})}function At(e){return{binding:0,visibility:e,buffer:{type:`uniform`}}}function jt(e,t){return e.createBindGroupLayout({entries:[At(t)]})}function Mt(e,t,n){return e.createBindGroup({layout:t,entries:[{binding:0,resource:{buffer:n}}]})}function Nt(e,t){return e.createBindGroupLayout({entries:[At(t),{binding:1,visibility:GPUShaderStage.FRAGMENT,texture:{}},{binding:2,visibility:GPUShaderStage.FRAGMENT,sampler:{}}]})}function H(e,t){return{layout:e.createPipelineLayout({bindGroupLayouts:t.bindGroupLayouts}),multisample:{count:t.msaaCount??1},vertex:{module:t.module,entryPoint:`vertex_main`,buffers:t.buffers},fragment:{module:t.module,entryPoint:`fragment_main`,targets:[{format:t.format,blend:kt}]},depthStencil:t.depthStencil,primitive:t.primitive??{topology:`triangle-strip`}}}function Pt(e){switch(e){case`vertex`:return GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST;case`index`:return GPUBufferUsage.INDEX|GPUBufferUsage.COPY_DST;case`uniform`:return GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST;case`storage`:return GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST}}var U=class{constructor(e,t=0,n=1){this._kind=e,this._minBytes=t,this._growth=n,this.buffer=null,this._bytes=0}ensure(e,t,n){return this.buffer&&t<=this._bytes?!1:(this.buffer&&(n?n(this.buffer):this.buffer.destroy()),this._bytes=Math.max(t*this._growth,this._minBytes),this.buffer=e.createBuffer({size:this._bytes,usage:Pt(this._kind)}),!0)}write(e,t,n){this.ensure(e,t.byteLength,n);let r=this.buffer;return e.queue.writeBuffer(r,0,t),r}destroy(){this.buffer?.destroy(),this.buffer=null,this._bytes=0}},W=256,Ft=class extends T{constructor(...e){super(...e),this.pipeline=null,this.bindLayout=null,this.bindGroup=null,this.edgeBuf=new U(`storage`),this.tileBuf=new U(`uniform`)}async init(e,t,n){this.isReady||=(this.bindLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX,buffer:{type:`uniform`,hasDynamicOffset:!0}},{binding:1,visibility:GPUShaderStage.VERTEX,buffer:{type:`read-only-storage`}}]}),this.pipeline=e.createRenderPipeline(H(e,{module:e.createShaderModule({code:Ot}),bindGroupLayouts:[this.bindLayout],format:t,msaaCount:n,depthStencil:z()})),!0)}draw(e,t,n,r,i,a){if(!this.isReady||!this.pipeline||!this.bindLayout||r.length===0)return;let o=r.length*W,s=this.edgeBuf.ensure(e,n.byteLength),c=this.tileBuf.ensure(e,o);(s||c||!this.bindGroup)&&(this.bindGroup=e.createBindGroup({layout:this.bindLayout,entries:[{binding:0,resource:{buffer:this.tileBuf.buffer,size:80}},{binding:1,resource:{buffer:this.edgeBuf.buffer}}]})),this.edgeBuf.write(e,n);let l=new Float32Array(o/4);r.forEach((e,t)=>{l.set(e.mvp,t*W/4),l[t*W/4+16]=e.rect[2],l[t*W/4+17]=e.rect[3]}),this.tileBuf.write(e,l),t.setPipeline(this.pipeline);let u=n.length/12;r.forEach(({rect:e},n)=>{let r=ie(e,[0,0,i,a]);r&&(t.setViewport(e[0],e[1],e[2],e[3],0,1),t.setScissorRect(r[0],r[1],r[2],r[3]),t.setBindGroup(0,this.bindGroup,[n*W]),t.draw(4,u))})}destroy(){this.edgeBuf.destroy(),this.tileBuf.destroy(),this.bindGroup=null,this.pipeline=null,this.bindLayout=null,this.isReady=!1}},It=`// Progressive cinematic ray march (VOLUME_RENDER_MODE.CINEMATIC) of one
// render tile; cinematicCommon.wgsl is prepended. One sample per pixel per
// frame: jittered ray start, sub-pixel offset, soft light cone and a random AO
// direction all change every frame, so the running sum in \`accum\` converges
// to an anti-aliased image with soft shadows. Frame 0 also stores the first
// hit's depth, which the display pass writes so meshes composite by depth.

struct Params {
  mm2frac: mat4x4f,
  gradToMM: mat4x4f, // upper 3x3: dHU/dvoxel (RAS texture axes) -> dHU/dmm
  invMVP: mat4x4f, // the render tile's MVP, inverted: NDC -> mm
  view: vec4f, // resX, resY, volumetric (normal-free) diffuse term, specular scale
  light: vec4f, // xyz toward light (world), w = tan(cone half angle)
  tf: vec4f, // huMin, huMax, gMax (HU/mm), refStep (mm)
  march: vec4f, // stepMM, frame, shadow strength, ambient
  ao: vec4f, // strength, radius (mm), light intensity, shininess
  ext: vec4f, // extinction voxel (mm), empty-skip lod, empty-skip distance (mm), tan(AO cone)
  // NiiVue clip planes in texture space, scaled so dot(xyz, p) - w is mm from
  // the plane; >= 0 is the side a solid clip keeps.
  clip: array<vec4f, 6>,
  clipN: array<vec4f, 6>, // unit plane normals in mm space
  clipInfo: vec4f, // active plane count, cutaway (0/1), -, -
  labelInfo: vec4f, // labels on (0/1), unlabeled tissue scale, label colour blend (0 = label materials), background visible (0/1)
  overlayInfo: vec4f, // standard overlays on, clip with anatomy, inverse gamma, correct step opacity
  lighting: vec4f, // mode (0 = exact, 1 = unbiased stochastic, 2 = 2-layer deferred), opacity correction, cut faces: 1 / peak alpha (0 = off), extinction per refStep
  clipColor: vec4f, // cut-face tint: rgb (sRGB), strength (0 = none)
}

const LUMA = vec3f(0.2126, 0.7152, 0.0722);
// Specialized per pipeline (0 = exact, 1 = unbiased stochastic, 2 = 2-layer deferred)
// so unused lighting accumulators are dead-code-eliminated and register occupancy stays high.
override LIGHT_MODE: u32 = 0u;

@group(0) @binding(1) var gradTex: texture_3d<f32>; // .xyz = dHU/dvox, .w = HU
@group(0) @binding(2) var samp: sampler;
@group(0) @binding(3) var tfColor: texture_2d<f32>;
@group(0) @binding(4) var tfMat: texture_2d<f32>;
@group(0) @binding(6) var<uniform> P: Params;
@group(0) @binding(7) var<storage, read_write> accum: array<vec4f>;
@group(0) @binding(8) var extTex: texture_3d<f32>; // .r = extinction per mm, .g = conservative occupancy, half res + mips
@group(0) @binding(9) var matTex: texture_3d<u32>;
@group(0) @binding(10) var matTable: texture_2d<f32>;
@group(0) @binding(11) var<storage, read_write> depthOut: array<f32>; // NDC depth of the first hit, frame 0
@group(0) @binding(12) var overlayTex: texture_3d<f32>;

var<private> rng: u32;

fn pcg(v: u32) -> u32 {
  let s = v * 747796405u + 2891336453u;
  let w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}

// 24 bits, exact in f32, so the result stays below 1: a 32-bit value can
// round up to 1.0, and a reservoir pick needs rand() * sum < share.
fn u01(v: u32) -> f32 {
  return f32(v >> 8u) * (1.0 / 16777216.0);
}

fn rand() -> f32 {
  rng = pcg(rng);
  return u01(rng);
}

// Interleaved Gradient Noise (Jimenez 2014): blue-noise-like spatial hash.
fn ign(p: vec2f) -> f32 {
  return fract(52.9829189 * fract(dot(p, vec2f(0.06711056, 0.00583715))));
}

// Extra extinction per mm that makes a cut face solid. A colormap without an
// edge alpha \`E\` is translucent, so the face would show the noisy normals of
// the tissue behind it. The ramp leaves near-empty voxels (partial volume, air
// noise) alone: solid, they would draw a dark film and halo on the cut plane.
fn cutExtinction(a: f32) -> f32 {
  return smoothstep(0.1, 0.5, a * P.lighting.z) * P.lighting.w / P.tf.w;
}

// Solid clip keeps the intersection of the planes' kept sides; cutaway removes
// exactly that intersection (NiiVue's convention). Used by the overlay march.
fn isVisible(p: vec3f) -> bool {
  let count = i32(P.clipInfo.x);
  if (count == 0) { return true; }
  var inAll = true;
  for (var i = 0; i < count; i++) {
    inAll = inAll && (dot(P.clip[i].xyz, p) - P.clip[i].w >= 0.0);
  }
  return inAll != (P.clipInfo.y > 0.5);
}

// Cone-traced transmittance with precomputed frac-space direction \`df\`,
// ray-box exit, optional clip interval, and incremental mip LOD (no log2/step).
fn coneTransmittance(
  pf: vec3f,
  df: vec3f,
  tanHalf: f32,
  maxMM: f32,
  hasClip: bool,
  jitter: f32,
  k: f32,
  tauLimit: f32,
) -> f32 {
  let safeDf = select(df, vec3f(1e-9), abs(df) < vec3f(1e-9));
  let invDf = 1.0 / safeDf;
  let ta = (vec3f(0.0) - pf) * invDf;
  let tb = (vec3f(1.0) - pf) * invDf;
  let tEnter = max(max(min(ta.x, tb.x), min(ta.y, tb.y)), min(ta.z, tb.z));
  let tEnd = min(maxMM, min(min(max(ta.x, tb.x), max(ta.y, tb.y)), max(ta.z, tb.z)));
  let base = P.ext.x;
  var t = base * (0.5 + 0.5 * jitter);
  // Negated range check also rejects NaN (e.g. zero-gradient drawn labels in air).
  if (!(t >= tEnter && t <= tEnd)) { return 1.0; }
  var cLo = -1e30;
  var cHi = 1e30;
  let isCutaway = P.clipInfo.y > 0.5;
  var tLimit = tEnd;
  if (hasClip) {
    let count = i32(P.clipInfo.x);
    for (var i = 0; i < count; i++) {
      let f0 = dot(P.clip[i].xyz, pf) - P.clip[i].w;
      let fd = dot(P.clip[i].xyz, df);
      if (abs(fd) < 1e-8) {
        if (f0 < 0.0) { cHi = -1e30; }
        continue;
      }
      let tc = -f0 / fd;
      if (fd > 0.0) { cLo = max(cLo, tc); } else { cHi = min(cHi, tc); }
    }
    if (!isCutaway) {
      t = max(t, cLo);
      tLimit = min(tEnd, cHi);
      if (t > tLimit) { return 1.0; }
    }
  }
  let twoTan = 2.0 * tanHalf;
  let nearEnd = min(tLimit, base / max(twoTan, 1e-6));
  let dtNear = k * base;
  var tau = 0.0;
  for (var i = 0; i < 128; i++) {
    if (t > nearEnd) { break; }
    if (!hasClip || !isCutaway || t < cLo || t >= cHi) {
      tau += textureSampleLevel(extTex, samp, pf + df * t, 0.0).r * dtNear;
      if (tau > tauLimit) { return exp(-tau); }
    }
    t += dtNear;
  }
  if (t <= tLimit) {
    let ratio = 1.0 + k * twoTan;
    let dLod = log2(ratio);
    var lod = max(0.0, log2(twoTan * t / base));
    for (var i = 0; i < 64; i++) {
      if (t > tLimit) { break; }
      let dt = k * twoTan * t;
      if (!hasClip || !isCutaway || t < cLo || t >= cHi) {
        tau += textureSampleLevel(extTex, samp, pf + df * t, lod).r * dt;
        if (tau > tauLimit) { return exp(-tau); }
      }
      t *= ratio;
      lod += dLod;
    }
  }
  return exp(-tau);
}

// Nearest label at a point jittered by up to half a voxel: across frames the
// pick follows trilinear weights, so label boundaries average out smoothly.
// Stateless hash of (matSeed, stepIdx) so empty-space skip counts never perturb
// either label jitter or lighting RNG across GPUs.
fn materialId(pf: vec3f, dims: vec3i, matSeed: u32, stepIdx: u32) -> u32 {
  let h = pcg(matSeed ^ stepIdx);
  let jitter = vec3f(f32(h & 1023u), f32((h >> 10u) & 1023u), f32((h >> 20u) & 1023u)) * (1.0 / 1024.0) - 0.5;
  let v = clamp(vec3i(floor(pf * vec3f(dims) + jitter)), vec3i(0), dims - 1);
  return textureLoad(matTex, v, 0).r;
}

fn orthoBasis(n: vec3f) -> mat3x3f {
  let a = select(vec3f(1.0, 0.0, 0.0), vec3f(0.0, 1.0, 0.0), abs(n.x) > 0.9);
  let t = normalize(cross(a, n));
  return mat3x3f(t, cross(n, t), n);
}

fn sampleCosineHemisphere(n: vec3f, u: vec2f) -> vec3f {
  let r = sqrt(u.x);
  let phi = 6.2831853 * u.y;
  return orthoBasis(n) * vec3f(r * cos(phi), r * sin(phi), sqrt(max(1.0 - r * r, 0.0)));
}

fn srgbToLinear(c: vec3f) -> vec3f {
  return pow(c, vec3f(2.2));
}

// Light lost to shadow and occlusion at one sample, where lit = A * AO +
// B * shadow. B is 0 on a cut face, which takes AO only.
fn secondaryLoss(lift: vec3f, n: vec3f, A: vec3f, B: vec3f, lightDF: vec3f, hasClip: bool) -> vec3f {
  var shadow = 1.0;
  if (P.march.z > 0.0 && any(B > vec3f(0.0))) {
    shadow = mix(1.0, coneTransmittance(lift, lightDF, P.light.w, 1e5, hasClip, rand(), 0.5, 6.0), P.march.z);
  }
  var occl = 1.0;
  if (P.ao.x > 0.0) {
    let aoDir = sampleCosineHemisphere(n, vec2f(rand(), rand()));
    let aoDF = (P.mm2frac * vec4f(aoDir, 0.0)).xyz;
    occl = mix(1.0, coneTransmittance(lift, aoDF, P.ext.w, P.ao.y, hasClip, rand(), 0.5, 6.0), P.ao.x);
  }
  return A * (1.0 - occl) + B * (1.0 - shadow);
}

@compute @workgroup_size(8, 8)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let res = vec2u(P.view.xy);
  if (gid.x >= res.x || gid.y >= res.y) { return; }
  let frame = u32(P.march.y);
  let isStochastic = LIGHT_MODE == 1u;
  let isDeferred = LIGHT_MODE == 2u;
  rng = pcg(gid.x + pcg(gid.y + pcg(frame)));
  let matSeed = pcg(rng ^ 0x9e3779b9u);

  // Exact/stochastic modes keep PCG sampling (matches reference snapshots);
  // deferred mode uses spatial IGN + full-period u32 R2/golden-ratio Weyl
  // sequences (odd multipliers -> period 2^32 frames, no float precision loss).
  let bn0 = ign(vec2f(gid.xy));
  let bn1 = ign(vec2f(gid.xy) + vec2f(17.0, 31.0));
  let r2f = vec2f(u01(frame * 3242174889u), u01(frame * 2447445413u));
  let phi1f = u01(frame * 2654435769u);
  var jitter: vec2f;
  if (isDeferred) {
    jitter = fract(vec2f(bn0, bn1) + r2f);
  } else {
    jitter = vec2f(rand(), rand());
  }
  var ndc = ((vec2f(gid.xy) + jitter) / vec2f(res)) * 2.0 - 1.0;
  ndc.y = -ndc.y;
  // Orthographic: unproject the near and far planes (WebGPU NDC depth 0..1).
  let nearW = P.invMVP * vec4f(ndc, 0.0, 1.0);
  let farW = P.invMVP * vec4f(ndc, 1.0, 1.0);
  let origin = nearW.xyz / nearW.w;
  let farMM = farW.xyz / farW.w;
  let dir = normalize(farMM - origin);
  // Orthographic depth is linear in distance from the near plane.
  let depthPerMM = 1.0 / max(length(farMM - origin), 1e-6);
  var depth = 1.0;

  let ro = (P.mm2frac * vec4f(origin, 1.0)).xyz;
  let df = (P.mm2frac * vec4f(dir, 0.0)).xyz;
  let inv = 1.0 / df;
  let ta = (vec3f(0.0) - ro) * inv;
  let tb = (vec3f(1.0) - ro) * inv;
  var tNear = max(max(min(ta.x, tb.x), min(ta.y, tb.y)), max(min(ta.z, tb.z), 0.0));
  var tFar = min(min(max(ta.x, tb.x), max(ta.y, tb.y)), max(ta.z, tb.z));
  let rayNear = tNear;
  let rayFar = tFar;

  // Clip planes as a ray interval [clipLo, clipHi] (t in mm): a solid clip
  // marches only inside it, a cutaway jumps over it. Either way the ray gets
  // shorter. The plane bounding what is visible gives the cut face's normal.
  var clipLo = -1e30;
  var clipHi = 1e30;
  var loN = vec3f(0.0);
  var hiN = vec3f(0.0);
  for (var i = 0; i < i32(P.clipInfo.x); i++) {
    let f0 = dot(P.clip[i].xyz, ro) - P.clip[i].w;
    let fd = dot(P.clip[i].xyz, df);
    if (abs(fd) < 1e-8) {
      if (f0 < 0.0) { clipHi = -1e30; }
      continue;
    }
    let tc = -f0 / fd;
    if (fd > 0.0 && tc > clipLo) { clipLo = tc; loN = P.clipN[i].xyz; }
    if (fd < 0.0 && tc < clipHi) { clipHi = tc; hiN = P.clipN[i].xyz; }
  }
  // With no active plane there is nothing to cut away.
  let hasClip = P.clipInfo.x > 0.5;
  let isCutaway = P.clipInfo.y > 0.5 && hasClip;
  var faceT = -1e30; // samples within a voxel past faceT lie on the cut face
  var faceN = vec3f(0.0);
  if (!isCutaway) {
    if (clipLo > tNear) { faceT = clipLo; faceN = loN; }
    tNear = max(tNear, clipLo);
    tFar = min(tFar, clipHi);
  } else if (clipLo < clipHi) {
    faceT = clipHi;
    faceN = hiN;
  }

  let stepMM = P.march.x;
  let ambient = P.march.w;
  let lightI = P.ao.z;
  let shininess = P.ao.w;
  let volTerm = P.view.z;
  let isLabelOn = P.labelInfo.x > 0.5;
  let matDims = vec3i(textureDimensions(matTex));
  let gradToMM3 = mat3x3f(P.gradToMM[0].xyz, P.gradToMM[1].xyz, P.gradToMM[2].xyz);
  let L = P.light.xyz;
  let lightDF = (P.mm2frac * vec4f(L, 0.0)).xyz;
  let h = normalize(L - dir);
  let clipColorLin = srgbToLinear(P.clipColor.rgb);
  let stepRatio = P.lighting.y * stepMM / P.tf.w;
  let liftScale = 1.5 * P.ext.x;
  let ert = select(0.995, 0.985, isDeferred);
  // Half-res extinction groups voxels in pairs (ceil(dims/2)), so odd axes
  // need dims / (2 * extDims) to keep occupancy lookups aligned near the far edge.
  let occScale = vec3f(textureDimensions(gradTex)) / (2.0 * vec3f(textureDimensions(extTex, 0)));

  // A hidden background marches no anatomy; overlays below still draw.
  if (P.labelInfo.w < 0.5) { tFar = tNear; }
  var acc = vec4f(0.0);
  var prevMag = 0.0;
  var prevN = vec3f(0.0);

  // Mode 1 (unbiased stochastic): separate A (ambient/AO) and B (direct/shadow)
  // reservoirs so unlit samples never steal the shadow cone from lit ones.
  var pickSumA = 0.0;
  var pickLumA = 0.0;
  var pickPfA = vec3f(0.0);
  var pickNA = vec3f(0.0);
  var pickA = vec3f(0.0);
  var pickSumB = 0.0;
  var pickLumB = 0.0;
  var pickPfB = vec3f(0.0);
  var pickNB = vec3f(0.0);
  var pickB = vec3f(0.0);

  // Mode 2 (2-layer deferred lockstep): splits the front surface slab (4 voxels)
  // from deeper structures, then traces 1-2 cone pairs after the loop.
  let clusterDist = 2.0 * P.ext.x;
  var t0Start = -1e30;
  var sumA0 = vec3f(0.0);
  var sumB0 = vec3f(0.0);
  var wSum0 = 0.0;
  var pfSum0 = vec3f(0.0);
  var nSum0 = vec3f(0.0);
  var sumA1 = vec3f(0.0);
  var sumB1 = vec3f(0.0);
  var wSum1 = 0.0;
  var pfSum1 = vec3f(0.0);
  var nSum1 = vec3f(0.0);

  let rayJitter = select(rand(), fract(bn0 + 0.37 + phi1f), isDeferred);
  var t = tNear + stepMM * rayJitter;
  var inEmpty = true;
  for (var i = 0; i < 8192; i++) {
    if (isCutaway && t >= clipLo && t < clipHi) {
      // Keep the jittered lattice so the cut face is sampled like any surface.
      t += ceil((clipHi - t) / stepMM) * stepMM;
      inEmpty = true;
    }
    if (t >= tFar) { break; }
    let tSample = t;
    let pf = ro + df * t;
    let stepScale = select(1.0, 1.0 + 1.5 * acc.a, isDeferred);
    let curStep = stepMM * stepScale;
    t += curStep;
    let onCut = tSample >= faceT && tSample - faceT < 1.5 * P.tf.w;
    // Hierarchical conservative empty-space skip using extTex.g (max occupancy
    // over the 4x4x4 neighborhood + 1D TF range prefix sum).
    if (inEmpty && !onCut) {
      let opf = pf * occScale;
      if (textureSampleLevel(extTex, samp, opf, P.ext.y + 1.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 2.0 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      if (textureSampleLevel(extTex, samp, opf, P.ext.y - 1.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 0.5 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      if (textureSampleLevel(extTex, samp, opf, 0.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 0.25 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      inEmpty = false;
    }
    var id = 0u;
    if (isLabelOn) {
      let stepIdx = u32(max(0.0, floor((tSample - tNear) / stepMM + 0.5)));
      id = materialId(pf, matDims, matSeed, stepIdx);
      if (id == HIDDEN_LABEL || (id == 0u && P.labelInfo.y <= 0.0)) {
        prevMag = 0.0;
        if (!onCut && textureSampleLevel(extTex, samp, pf * occScale, 0.0).g <= 0.0) {
          inEmpty = true;
          t = tSample + max(curStep, 0.25 * P.ext.z);
          if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        }
        continue;
      }
    }
    let gh = textureSampleLevel(gradTex, samp, pf, 0.0);
    let hu = gh.w;
    let g = gradToMM3 * gh.xyz;
    let mag = length(g);
    let uv = tfUV(hu, select(mag, P.tf.z, onCut), P.tf);
    var c = textureSampleLevel(tfColor, samp, uv, 0.0);
    c.a = classifyAlpha(id, c.a, hu, P.labelInfo);
    if (c.a < 0.001) {
      prevMag = 0.0;
      if (!onCut && textureSampleLevel(extTex, samp, pf * occScale, 0.0).g <= 0.0) {
        inEmpty = true;
        t = tSample + max(curStep, 0.25 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
      }
      continue;
    }
    // m.g is surfaceness from the gradient ramp; labelled tissue uses it too.
    let m = textureSampleLevel(tfMat, samp, uv, 0.0);
    var specular = m.r;
    var surfBase = m.g;
    if (id != 0u && P.labelInfo.z > 0.0) {
      c = vec4f(mix(c.rgb, material(2u * id).rgb, P.labelInfo.z), c.a);
    } else if (id != 0u) {
      c = vec4f(material(2u * id).rgb, c.a);
      let mat = material(2u * id + 1u);
      surfBase = max(m.g, mat.w);
      specular = mat.z * surfBase;
    }
    // First hit, as the classic renderer's (table alpha >= 0.01).
    if (depth >= 1.0 && c.a >= 0.01 && P.lighting.y > 0.0) { depth = tSample * depthPerMM; }
    var a = 1.0 - pow(1.0 - min(c.a, 0.9999), stepRatio * stepScale);
    if (onCut && id == 0u) { a = 1.0 - (1.0 - a) * exp(-cutExtinction(c.a) * curStep); }
    if (a < 0.0005) {
      prevMag = 0.0;
      continue;
    }
    // Normal reuse (Bannerman): while the magnitude falls off past a boundary,
    // keep the normal from the boundary rather than the noisy interior one.
    var n = -g / max(mag, 1e-6);
    if (mag < prevMag) { n = prevN; }
    if (onCut) { n = faceN; }
    prevMag = mag;
    prevN = n;
    if (dot(n, dir) > 0.0) { n = -n; }

    let spec = specular * P.view.w;
    let surf = select(surfBase, 1.0, onCut);
    let weight = (1.0 - acc.a) * a;
    let tint = select(0.0, P.clipColor.w, onCut);
    let albedo = mix(srgbToLinear(c.rgb), clipColorLin, tint);
    let ndl = max(dot(n, L), 0.0);
    let diffuse = mix(volTerm, ndl, surf);
    var sp = 0.0;
    if (spec > 0.0 && ndl > 0.0) {
      sp = spec * pow(max(dot(n, h), 0.0), shininess);
    }
    var A = albedo * ambient;
    var B = albedo * (lightI * diffuse) + vec3f(lightI * sp);
    if (onCut) {
      A = albedo * 0.6;
      B = vec3f(0.0);
    }
    if (isDeferred) {
      acc.a += weight;
      if (t0Start < -1e20 || tSample - t0Start <= clusterDist) {
        if (t0Start < -1e20 && weight > 0.002) { t0Start = tSample; }
        sumA0 += A * weight;
        sumB0 += B * weight;
        wSum0 += weight;
        pfSum0 += pf * weight;
        nSum0 += n * weight;
      } else {
        sumA1 += A * weight;
        sumB1 += B * weight;
        wSum1 += weight;
        pfSum1 += pf * weight;
        nSum1 += n * weight;
      }
    } else if (isStochastic) {
      acc += vec4f((A + B) * weight, weight);
      // Match the exact path's secondary-ray threshold so hazy volumes converge identically.
      if (weight > 0.002) {
        let lumA = dot(A, LUMA) + 1e-6;
        let wA = weight * lumA;
        pickSumA += wA;
        if (rand() * pickSumA < wA) {
          pickLumA = lumA;
          pickPfA = pf;
          pickNA = n;
          pickA = A;
        }
        if (any(B > vec3f(0.0))) {
          let lumB = dot(B, LUMA) + 1e-6;
          let wB = weight * lumB;
          pickSumB += wB;
          if (rand() * pickSumB < wB) {
            pickLumB = lumB;
            pickPfB = pf;
            pickNB = n;
            pickB = B;
          }
        }
      }
    } else {
      acc += vec4f((A + B) * weight, weight);
      if (weight > 0.002) {
        let lift = pf + (P.mm2frac * vec4f(n * liftScale, 0.0)).xyz;
        acc = vec4f(acc.rgb - weight * secondaryLoss(lift, n, A, B, lightDF, hasClip), acc.a);
      }
    }
    if (acc.a > ert) { break; }
  }

  if (isDeferred) {
    var litRgb = vec3f(0.0);
    let coneJitter0 = fract(bn1 + 0.53 + phi1f);
    if (wSum0 > 0.0) {
      let nLen0 = length(nSum0);
      let n0 = select(-dir, nSum0 / nLen0, nLen0 > 1e-4);
      let lift0 = (pfSum0 / wSum0) + (P.mm2frac * vec4f(n0 * liftScale, 0.0)).xyz;
      var shadow0 = 1.0;
      if (P.march.z > 0.0 && any(sumB0 > vec3f(0.0))) {
        shadow0 = mix(1.0, coneTransmittance(lift0, lightDF, P.light.w, 1e5, hasClip, coneJitter0, 0.9, 5.0), P.march.z);
      }
      var occl0 = 1.0;
      if (P.ao.x > 0.0) {
        let aoU0 = fract(vec2f(bn0, bn1) + vec2f(0.23, 0.71) + r2f);
        let aoDir0 = sampleCosineHemisphere(n0, aoU0);
        let aoDF0 = (P.mm2frac * vec4f(aoDir0, 0.0)).xyz;
        occl0 = mix(1.0, coneTransmittance(lift0, aoDF0, P.ext.w, P.ao.y, hasClip, fract(coneJitter0 + 0.5), 0.9, 5.0), P.ao.x);
      }
      litRgb += sumA0 * occl0 + sumB0 * shadow0;
    }
    if (wSum1 > 0.002) {
      let nLen1 = length(nSum1);
      let n1 = select(-dir, nSum1 / nLen1, nLen1 > 1e-4);
      let lift1 = (pfSum1 / wSum1) + (P.mm2frac * vec4f(n1 * liftScale, 0.0)).xyz;
      var shadow1 = 1.0;
      if (P.march.z > 0.0 && any(sumB1 > vec3f(0.0))) {
        shadow1 = mix(1.0, coneTransmittance(lift1, lightDF, P.light.w, 1e5, hasClip, fract(coneJitter0 + 0.37), 0.9, 5.0), P.march.z);
      }
      var occl1 = 1.0;
      if (P.ao.x > 0.0) {
        let aoU1 = fract(vec2f(bn1, bn0) + vec2f(0.61, 0.19) + r2f);
        let aoDir1 = sampleCosineHemisphere(n1, aoU1);
        let aoDF1 = (P.mm2frac * vec4f(aoDir1, 0.0)).xyz;
        occl1 = mix(1.0, coneTransmittance(lift1, aoDF1, P.ext.w, P.ao.y, hasClip, fract(coneJitter0 + 0.87), 0.9, 5.0), P.ao.x);
      }
      litRgb += sumA1 * occl1 + sumB1 * shadow1;
    } else {
      litRgb += sumA1 + sumB1;
    }
    acc = vec4f(litRgb, acc.a);
  } else if (isStochastic) {
    var loss = vec3f(0.0);
    if (pickSumB > 0.0 && P.march.z > 0.0) {
      let liftB = pickPfB + (P.mm2frac * vec4f(pickNB * liftScale, 0.0)).xyz;
      let shadow = mix(1.0, coneTransmittance(liftB, lightDF, P.light.w, 1e5, hasClip, rand(), 0.5, 6.0), P.march.z);
      loss += (pickSumB / pickLumB) * pickB * (1.0 - shadow);
    }
    if (pickSumA > 0.0 && P.ao.x > 0.0) {
      let liftA = pickPfA + (P.mm2frac * vec4f(pickNA * liftScale, 0.0)).xyz;
      let aoDir = sampleCosineHemisphere(pickNA, vec2f(rand(), rand()));
      let aoDF = (P.mm2frac * vec4f(aoDir, 0.0)).xyz;
      let occl = mix(1.0, coneTransmittance(liftA, aoDF, P.ext.w, P.ao.y, hasClip, rand(), 0.5, 6.0), P.ao.x);
      loss += (pickSumA / pickLumA) * pickA * (1.0 - occl);
    }
    acc = vec4f(acc.rgb - loss, acc.a);
  }

  // Reuse the standard renderer's classified, registered overlay texture.
  // A separate march preserves activations in transparent/removed anatomy;
  // clipPlaneOverlay opts into clipping them with the background.
  if (P.overlayInfo.x > 0.5) {
    let overlayStep = max(stepMM, P.tf.w);
    let overlayVoxels = overlayStep * length(df * vec3f(textureDimensions(overlayTex)));
    let start = rayNear + overlayStep * rayJitter;
    var overlayT = start;
    let fastStep = 1.9 * overlayStep;
    for (var i = 0; i < 8192 && overlayT < rayFar; i++) {
      let p = ro + df * overlayT;
      if ((P.overlayInfo.y < 0.5 || isVisible(p)) && textureSampleLevel(overlayTex, samp, p, 0.0).a >= 0.01) { break; }
      overlayT += fastStep;
    }
    overlayT = start + max(0.0, floor((overlayT - fastStep - start) / overlayStep)) * overlayStep;
    var overlay = vec4f(0.0);
    var first = 1e30;
    var farthest = 0.0;
    for (var i = 0; i < 8192 && overlayT < rayFar; i++) {
      let p = ro + df * overlayT;
      if (P.overlayInfo.y < 0.5 || isVisible(p)) {
        let c = textureSampleLevel(overlayTex, samp, p, 0.0);
        if (c.a >= 0.01) {
          first = min(first, overlayT);
          farthest = overlayT;
          let a = select(c.a, 1.0 - pow(1.0 - min(c.a, 0.9999), overlayVoxels), P.overlayInfo.w > 0.5);
          let rgb = srgbToLinear(pow(c.rgb, vec3f(P.overlayInfo.z)));
          overlay += (1.0 - overlay.a) * vec4f(rgb * a, a);
          if (overlay.a > 0.995) { break; }
        }
      }
      overlayT += overlayStep;
    }
    // Match the classic renderer's depth-aware overlay mix, in texture units.
    if (overlay.a > 0.001) {
      var amount = overlay.a;
      let behind = max(0.0, farthest - depth / depthPerMM) * length(df);
      if (acc.a <= 0.0) { amount = 1.0; }
      else { amount *= 1.0 - acc.a * pow(min(behind / 0.5, 1.0), 0.3); }
      acc = vec4f(mix(acc.rgb, overlay.rgb, amount), max(acc.a, overlay.a));
      depth = min(depth, first * depthPerMM);
    }
  }

  let idx = gid.y * res.x + gid.x;
  let prev = select(accum[idx], vec4f(0.0), frame == 0u);
  accum[idx] = prev + acc;
  // Not min-accumulated across jittered frames: frame 0 fixes the depth.
  if (frame == 0u) { depthOut[idx] = depth; }
}
`,Lt=`// Prepended to the march and extinction passes so primary rays and shadows
// classify identically. tf = (huMin, huMax, gMax HU/mm, refStep mm).

// Texel-centre mapping onto the 256 x 64 table. The gradient axis is
// sqrt-spaced to spend rows on the small gradients where tissue lives.
fn tfUV(hu: f32, g: f32, tf: vec4f) -> vec2f {
  let x = clamp((hu - tf.x) / (tf.y - tf.x), 0.0, 1.0);
  let y = sqrt(clamp(g / tf.z, 0.0, 1.0));
  return vec2f(x * (255.0 / 256.0) + (0.5 / 256.0), y * (63.0 / 64.0) + (0.5 / 64.0));
}

// Labels pick the material; the intensity still shapes it. \`matTable\` (a
// 512 x 1 RGBA32F texture, two texels per label: rgb + opacity, then HU ramp
// lo/hi, specular, surfaceness floor) and \`matTex\` (material id per voxel,
// 255 = hidden) are declared by each pass.
const HIDDEN_LABEL: u32 = 255u;

fn material(i: u32) -> vec4f {
  return textureLoad(matTable, vec2u(i, 0u), 0);
}

// Table alpha (per refStep) of a labelled sample: the label's opacity times
// its HU ramp, so the surface sits within the partial-volume voxels.
fn labelAlpha(id: u32, hu: f32) -> f32 {
  if (id == HIDDEN_LABEL) { return 0.0; }
  let ramp = material(2u * id + 1u);
  return material(2u * id).a * smoothstep(ramp.x, ramp.y, hu);
}

// Table alpha of a sample, shared so primary and shadow rays agree. tfA is
// the base table's alpha here (or its max over gradients, for the empty
// test); info is labelInfo (labels on, unlabeled scale, blend, -).
fn classifyAlpha(id: u32, tfA: f32, hu: f32, info: vec4f) -> f32 {
  if (info.x < 0.5) { return tfA; } // no labels
  if (id == 0u) { return tfA * info.y; } // unlabeled tissue
  // Blend: the intensity table shapes the tissue, the label gates it.
  if (info.z > 0.0) { return tfA * material(2u * id).a; }
  return labelAlpha(id, hu); // label material ramp
}

// Extinction per mm of a table alpha defined per refStep mm. The clamp keeps
// fully opaque entries finite.
fn extinction(a: f32, refStep: f32) -> f32 {
  return -log(1.0 - min(a, 0.9999)) / refStep;
}
`,Rt=`// Resolve a tile's progressive accumulation inside NiiVue's render pass:
// mean, background composite, ACES tone map, sRGB encode. Writes the first
// hit's depth so meshes and the crosshair drawn after it depth-test against
// the volume. The triangle covers the tile's viewport.

struct Display {
  res: vec2f, // tile size, device px
  frames: f32,
  exposure: f32,
  bg: vec4f,
  origin: vec4f, // xy: tile left/top in the render target, device px
}

@group(0) @binding(0) var<storage, read> accum: array<vec4f>;
@group(0) @binding(1) var<uniform> D: Display;
@group(0) @binding(2) var<storage, read> depthIn: array<f32>;

struct FragOut {
  @location(0) color: vec4f,
  @builtin(frag_depth) depth: f32,
}

@vertex
fn vs(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
  let p = vec2f(f32((i << 1u) & 2u), f32(i & 2u));
  return vec4f(p * 2.0 - 1.0, 0.0, 1.0);
}

fn aces(x: vec3f) -> vec3f {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3f(0.0), vec3f(1.0));
}

@fragment
fn fs(@builtin(position) pos: vec4f) -> FragOut {
  let res = vec2u(D.res);
  let p = min(vec2u(max(pos.xy - D.origin.xy, vec2f(0.0))), res - 1u);
  let idx = p.y * res.x + p.x;
  let c = accum[idx] / max(D.frames, 1.0);
  let bgLin = pow(D.bg.rgb, vec3f(2.2)) * D.bg.a;
  let rgb = aces(c.rgb * D.exposure) + bgLin * (1.0 - c.a);
  var out: FragOut;
  out.color = vec4f(pow(rgb, vec3f(1.0 / 2.2)), c.a + D.bg.a * (1.0 - c.a));
  out.depth = depthIn[idx];
  return out;
}
`,zt=`// One mip level of the extinction chain: .r is mean extinction for cone
// tracing, .g is max conservative occupancy for empty-space skipping. Along an
// axis with an odd source size the destination has floor(n/2) texels, so each
// reads three source texels there; two would drop the last texel and shift
// coarse data away from where it sits, which breaks empty-space skipping.

@group(0) @binding(0) var src: texture_3d<f32>;
@group(0) @binding(1) var dst: texture_storage_3d<rgba16float, write>;

@compute @workgroup_size(4, 4, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let q = vec3i(gid);
  if (any(q >= vec3i(textureDimensions(dst)))) { return; }
  let srcDims = vec3i(textureDimensions(src));
  let last = srcDims - 1;
  let taps = vec3i(2) + (srcDims & vec3i(1));
  var sum = 0.0;
  var occ = 0.0;
  for (var z = 0; z < taps.z; z++) {
    for (var y = 0; y < taps.y; y++) {
      for (var x = 0; x < taps.x; x++) {
        let s = textureLoad(src, min(2 * q + vec3i(x, y, z), last), 0);
        sum += s.r;
        occ = max(occ, s.g);
      }
    }
  }
  textureStore(dst, q, vec4f(sum / f32(taps.x * taps.y * taps.z), occ, 0.0, 0.0));
}
`,Bt=`// Classify the volume once per transfer function (cinematicCommon.wgsl is
// prepended): .r is mean extinction (per mm) over each 2x2x2 block for cone
// tracing; .g is conservative occupancy (0/1) over the 4x4x4 neighborhood
// 2*q + [-1..2]^3 using the 1D TF prefix sum so band-pass TFs are never skipped
// across any trilinear cell a skip can cross.

struct ExtParams {
  gradToMM: mat4x4f,
  tf: vec4f, // huMin, huMax, gMax, refStep
  labelInfo: vec4f, // as Params.labelInfo in cinematic.wgsl
}

@group(0) @binding(0) var tfPrefix: texture_2d<u32>;
@group(0) @binding(1) var gradTex: texture_3d<f32>; // .xyz = dHU/dvox, .w = HU
@group(0) @binding(2) var tfColor: texture_2d<f32>;
@group(0) @binding(3) var samp: sampler;
@group(0) @binding(4) var<uniform> E: ExtParams;
@group(0) @binding(5) var outTex: texture_storage_3d<rgba16float, write>;
@group(0) @binding(6) var matTex: texture_3d<u32>;
@group(0) @binding(7) var matTable: texture_2d<f32>;

@compute @workgroup_size(4, 4, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let q = vec3i(gid);
  if (any(q >= vec3i(textureDimensions(outTex)))) { return; }
  let dims = vec3i(textureDimensions(gradTex));
  let toMM = mat3x3f(E.gradToMM[0].xyz, E.gradToMM[1].xyz, E.gradToMM[2].xyz);
  let isLabelOn = E.labelInfo.x > 0.5;
  var sigma = 0.0;
  var minHU = 1e30;
  var maxHU = -1e30;
  var hasUnlabeled = false;
  var hasLabel = false;
  var minRampLo = 1e30;
  for (var dz = -1; dz <= 2; dz++) {
    for (var dy = -1; dy <= 2; dy++) {
      for (var dx = -1; dx <= 2; dx++) {
        let p = clamp(2 * q + vec3i(dx, dy, dz), vec3i(0), dims - 1);
        let gh = textureLoad(gradTex, p, 0);
        let hu = gh.w;
        minHU = min(minHU, hu);
        maxHU = max(maxHU, hu);
        var id = 0u;
        if (isLabelOn) {
          id = textureLoad(matTex, p, 0).r;
          if (id == 0u) {
            hasUnlabeled = true;
          } else if (id != HIDDEN_LABEL && material(2u * id).a > 0.0) {
            hasLabel = true;
            if (E.labelInfo.z <= 0.0) {
              minRampLo = min(minRampLo, material(2u * id + 1u).x);
            }
          }
        }
        if (dx >= 0 && dx <= 1 && dy >= 0 && dy <= 1 && dz >= 0 && dz <= 1) {
          let g = length(toMM * gh.xyz);
          var a = textureSampleLevel(tfColor, samp, tfUV(hu, g, E.tf), 0.0).a;
          a = classifyAlpha(id, a, hu, E.labelInfo);
          sigma += extinction(a, E.tf.w);
        }
      }
    }
  }
  let span = E.tf.y - E.tf.x;
  let invSpan = select(1.0 / span, 0.0, abs(span) < 1e-12);
  let t0 = clamp((minHU - E.tf.x) * invSpan, 0.0, 1.0);
  let t1 = clamp((maxHU - E.tf.x) * invSpan, 0.0, 1.0);
  let lo = clamp(i32(floor(min(t0, t1) * 255.0)), 0, 255);
  let hi = clamp(i32(ceil(max(t0, t1) * 255.0)), 0, 255);
  let pHi = textureLoad(tfPrefix, vec2i(hi, 0), 0).r;
  let pLo = select(0u, textureLoad(tfPrefix, vec2i(lo - 1, 0), 0).r, lo > 0);
  let hasTF = pHi > pLo;
  let occ = select(
    sigma > 0.0 || hasTF,
    sigma > 0.0 ||
      (E.labelInfo.y > 0.0 && hasUnlabeled && hasTF) ||
      (hasLabel && select(maxHU >= minRampLo, hasTF, E.labelInfo.z > 0.0)),
    isLabelOn,
  );
  textureStore(outTex, q, vec4f(sigma * 0.125, select(0.0, 1.0, occ), 0.0, 0.0));
}
`,Vt=`// 3D Sobel of raw HU: derivative along one axis, [1,2,1] smoothing across the
// other two. Output is dHU/dvoxel in RAS texture axes, unnormalised, so the
// render pass can classify by calibrated gradient magnitude (HU/mm).

@group(0) @binding(0) var huTex: texture_3d<f32>;
@group(0) @binding(1) var outTex: texture_storage_3d<rgba16float, write>;

fn hu(p: vec3i, dims: vec3i) -> f32 {
  return textureLoad(huTex, clamp(p, vec3i(0), dims - 1), 0).r;
}

@compute @workgroup_size(4, 4, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
  let dims = vec3i(textureDimensions(huTex));
  let p = vec3i(gid);
  if (any(p >= dims)) { return; }
  var g = vec3f(0.0);
  for (var k = -1; k <= 1; k++) {
    for (var j = -1; j <= 1; j++) {
      let w = f32((2 - abs(j)) * (2 - abs(k)));
      g.x += w * (hu(p + vec3i(1, j, k), dims) - hu(p + vec3i(-1, j, k), dims));
      g.y += w * (hu(p + vec3i(j, 1, k), dims) - hu(p + vec3i(j, -1, k), dims));
      g.z += w * (hu(p + vec3i(j, k, 1), dims) - hu(p + vec3i(j, k, -1), dims));
    }
  }
  // Weights sum to 16, central difference spans 2 voxels; .w packs raw HU so
  // extinction and march read one 3D texture and huTex can be freed.
  textureStore(outTex, p, vec4f(g / 32.0, hu(p, dims)));
}
`,Ht=8,Ut=class extends d{constructor(...e){super(...e),this.device=null,this.sampler=null,this.marchModule=null,this.marchPipelines=[null,null,null],this.extinctionPipeline=null,this.downsamplePipeline=null,this.gradientPipeline=null,this.displayPipeline=null,this.extParams=null,this.querySet=null,this.queryResolve=null,this.queryRead=null,this.timedTiles=0,this.isQueryMapped=!1}ensure(e,t,n){return this.initTried||(this.initTried=!0,this.init(e,t,n)),this.isReady}init(e,t,n){this.device=e,this.sampler=e.createSampler({magFilter:`linear`,minFilter:`linear`});let r=t=>e.createComputePipeline({layout:`auto`,compute:{module:e.createShaderModule({code:t}),entryPoint:`main`}});this.marchModule=e.createShaderModule({code:Lt+It}),this.marchPipelines=[null,null,null],this.marchPipelines[0]=this._marchPipeline(0),this.extinctionPipeline=r(Lt+Bt),this.downsamplePipeline=r(zt),this.gradientPipeline=r(Vt);let i=e.createShaderModule({code:Rt});this.displayPipeline=e.createRenderPipeline({layout:`auto`,vertex:{module:i,entryPoint:`vs`},fragment:{module:i,entryPoint:`fs`,targets:[{format:n}]},primitive:{topology:`triangle-list`},depthStencil:{format:`depth24plus`,depthWriteEnabled:!0,depthCompare:`always`},multisample:{count:t}}),this.extParams=e.createBuffer({size:96,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this.matIdTex=this._uploadMaterialIds(/* @__PURE__ */ new Uint8Array(1),[1,1,1]),e.features.has(`timestamp-query`)&&(this.querySet=e.createQuerySet({type:`timestamp`,count:16}),this.queryResolve=e.createBuffer({size:256*Ht,usage:GPUBufferUsage.QUERY_RESOLVE|GPUBufferUsage.COPY_SRC}),this.queryRead=e.createBuffer({size:128,usage:GPUBufferUsage.MAP_READ|GPUBufferUsage.COPY_DST})),this.matTable=e.createTexture({size:[512,1],format:`rgba32float`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),this.isReady=!0}_texture3D(e,t,n,r=1){if(!this.device)throw Error(`cinematic: not initialized`);return this.device.createTexture({size:[e[0],e[1],e[2]],dimension:`3d`,format:t,usage:n,mipLevelCount:r})}_deleteTexture(e){e?.destroy()}_onOverlayChanged(){for(let e of this.tiles.values())e.marchBindGroup=null}_uploadIntensity(e,t){let n=this.device;this.huTex=this._texture3D(t,`r16float`,GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST),n.queue.writeTexture({texture:this.huTex},e,{bytesPerRow:t[0]*2,rowsPerImage:t[1]},[t[0],t[1],t[2]]),this.gradTex=this._texture3D(t,`rgba16float`,GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING)}_uploadMaterialIds(e,t){let n=this._texture3D(t,`r8uint`,GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST);return this.device?.queue.writeTexture({texture:n},e,{bytesPerRow:t[0],rowsPerImage:t[1]},[t[0],t[1],t[2]]),n}_uploadMaterialTable(e){this.matTable&&this.device&&this.device.queue.writeTexture({texture:this.matTable},e,{bytesPerRow:8192},[512,1])}_uploadTF(e){let t=this.device;if(!t)return;let n=(e,n,r,i)=>{let a=t.createTexture({size:[256,i],format:n,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return t.queue.writeTexture({texture:a},e,{bytesPerRow:256*r},[256,i]),a};for(let e of[this.tfColor,this.tfMat,this.tfMaxA])e?.destroy();this.tfColor=n(e.color,`rgba8unorm`,4,64),this.tfMat=n(e.material,`rg8unorm`,2,64),this.tfMaxA=n(e.maxAlphaPrefix,`r16uint`,2,1),this.tf=e}prepare(e,t,n,r,i,a,o){return this.device?this._prepareScene(t,n,r,i,a,o)?(this.needsGradient&&this._encodeGradient(e),this.needsExtinction&&this._encodeExtinction(e),!0):!1:(this.preparedThisFrame=!0,!1)}_dispatch3D(e,t){let n=this.device;if(!n)return;let r=e.beginComputePass();for(let[e,i,a]of t)r.setPipeline(e),r.setBindGroup(0,n.createBindGroup({layout:e.getBindGroupLayout(0),entries:i})),r.dispatchWorkgroups(Math.ceil(a[0]/4),Math.ceil(a[1]/4),Math.ceil(a[2]/4));r.end()}_encodeGradient(e){this.gradientPipeline&&this.huTex&&this.gradTex&&this.geometry&&(this._dispatch3D(e,[[this.gradientPipeline,[{binding:0,resource:this.huTex.createView()},{binding:1,resource:this.gradTex.createView()}],this.geometry.dims]]),this.needsGradient=!1)}_encodeExtinction(e){let t=this.device,n=this.geometry,r=this.tf;if(!t||!n||!r||!this.extinctionPipeline||!this.downsamplePipeline||!this.extParams||!this.sampler||!this.gradTex||!this.tfColor||!this.tfMaxA||!this.matIdTex||!this.matTable)return;let i=n.dims.map(e=>Math.ceil(e/2)),a=Math.floor(Math.log2(Math.max(...i)))+1;this.extTex?.destroy();let o=this._texture3D(i,`rgba16float`,GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING,a);this.extTex=o;let s=e=>o.createView({baseMipLevel:e,mipLevelCount:1});t.queue.writeBuffer(this.extParams,0,g(n,r,this.labelInfo,this.options?.opacityCorrection));let c=[[this.extinctionPipeline,[{binding:0,resource:this.tfMaxA.createView()},{binding:1,resource:this.gradTex.createView()},{binding:2,resource:this.tfColor.createView()},{binding:3,resource:this.sampler},{binding:4,resource:{buffer:this.extParams}},{binding:5,resource:s(0)},{binding:6,resource:this.matIdTex.createView()},{binding:7,resource:this.matTable.createView()}],i]];for(let e=1;e<a;e++)c.push([this.downsamplePipeline,[{binding:0,resource:s(e-1)},{binding:1,resource:s(e)}],i.map(t=>Math.max(1,t>>e))]);this._dispatch3D(e,c),this.needsExtinction=!1;for(let e of this.tiles.values())e.marchBindGroup=null}_createTile(e,t){let n=this.device;if(!n||!this.displayPipeline)throw Error(`cinematic: not ready`);let r=r=>n.createBuffer({size:e*t*r,usage:GPUBufferUsage.STORAGE}),i=e=>n.createBuffer({size:e,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),a=r(16),o=r(4),s=i(64);return{width:e,height:t,accum:a,depth:o,params:i(560),display:s,marchBindGroup:null,marchMode:-1,displayBindGroup:n.createBindGroup({layout:this.displayPipeline.getBindGroupLayout(0),entries:[{binding:0,resource:{buffer:a}},{binding:1,resource:{buffer:s}},{binding:2,resource:{buffer:o}}]}),frame:0,key:``,maxFrames:1,usedThisFrame:!1}}_freeTile(e){e.accum.destroy(),e.depth.destroy(),e.params.destroy(),e.display.destroy()}_marchPipeline(e){let t=this.marchPipelines[e];if(t)return t;if(!this.device||!this.marchModule)return null;let n=this.device.createComputePipeline({layout:`auto`,compute:{module:this.marchModule,entryPoint:`main`,constants:{LIGHT_MODE:e}}});return this.marchPipelines[e]=n,n}_marchBindGroup(e,t,n){if(e.marchBindGroup&&e.marchMode===t)return e.marchBindGroup;let r=this.device;return!r||!this.sampler||!this.gradTex||!this.extTex||!this.matIdTex||!this.tfColor||!this.tfMat||!this.matTable?null:(e.marchMode=t,e.marchBindGroup=r.createBindGroup({layout:n.getBindGroupLayout(0),entries:[{binding:1,resource:this.gradTex.createView()},{binding:2,resource:this.sampler},{binding:3,resource:this.tfColor.createView()},{binding:4,resource:this.tfMat.createView()},{binding:6,resource:{buffer:e.params}},{binding:7,resource:{buffer:e.accum}},{binding:8,resource:this.extTex.createView()},{binding:9,resource:this.matIdTex.createView()},{binding:10,resource:this.matTable.createView()},{binding:11,resource:{buffer:e.depth}},{binding:12,resource:(this.overlayTex??this.gradTex).createView()}]}),e.marchBindGroup)}draw(e,t,n){let r=this.device,i=this.options;if(!r||!i||!this.geometry||!this.tf||!this.displayPipeline)return;let a=i.isDeferredLighting?2:+!!i.isStochasticLighting,o=this._marchPipeline(a);if(!o)return;let{tile:s,width:c,height:l}=this._acquireTile(n,i),u=this._marchBindGroup(s,a,o);if(s.frame<s.maxFrames&&u){let t=b(n,s.frame,this.geometry,this.tf,i,this.labelInfo,!!this.overlayTex);r.queue.writeBuffer(s.params,0,t),s.frame===0&&this.timer.restart();let a=this.querySet&&!this.isQueryMapped&&this.timedTiles<Ht?this.timedTiles++:-1,d=e.beginComputePass(this.querySet&&a>=0?{timestampWrites:{querySet:this.querySet,beginningOfPassWriteIndex:2*a,endOfPassWriteIndex:2*a+1}}:void 0);d.setPipeline(o),d.setBindGroup(0,u),d.dispatchWorkgroups(Math.ceil(c/8),Math.ceil(l/8)),d.end(),this.querySet&&this.queryResolve&&this.queryRead&&a>=0&&(e.resolveQuerySet(this.querySet,2*a,2,this.queryResolve,256*a),e.copyBufferToBuffer(this.queryResolve,256*a,this.queryRead,16*a,16)),s.frame++}s.frame!==0&&(r.queue.writeBuffer(s.display,0,p([Math.floor(n.rect[0]),Math.floor(n.rect[1]),c,l],s.frame,i.exposure,n.background)),t.setPipeline(this.displayPipeline),t.setBindGroup(0,s.displayBindGroup),t.draw(3))}_onEndFrame(){!this.needsGradient&&this.huTex&&(this.huTex.destroy(),this.huTex=null),this._readTimestamps()}_readTimestamps(){let e=this.queryRead,t=this.timedTiles;if(!e||t===0)return;this.timedTiles=0,this.isQueryMapped=!0;let n=this.timer.generation;e.mapAsync(GPUMapMode.READ,0,16*t).then(()=>{let r=new BigUint64Array(e.getMappedRange(0,16*t)),i=0n;for(let e=0;e<t;e++)i+=r[2*e+1]-r[2*e];e.unmap(),this.timer.add(Number(i)/1e6,n)}).catch(()=>{}).finally(()=>{this.isQueryMapped=!1})}destroy(){if(this.device){for(let e of this.tiles.values())this._freeTile(e);this.tiles.clear(),this._freeVolume(),this.matIdTex?.destroy(),this.matTable?.destroy(),this.extParams?.destroy(),this.querySet?.destroy(),this.queryResolve?.destroy(),this.queryRead?.destroy(),this.querySet=this.queryResolve=this.queryRead=null,this.matIdTex=this.matTable=null,this.extParams=null,this.marchModule=null,this.marchPipelines=[null,null,null],this.device=null,this.isReady=!1}}},Wt=`struct ColorbarUniforms {
    canvasSize: vec2f,
    opacity: f32,
    radiusPx: f32,
    rect: vec4f,  // x, y, width, height in pixels
    borderColor: vec4f,
    borderPx: f32,
    _pad0: vec3f,
};

@group(0) @binding(0) var<uniform> u: ColorbarUniforms;
@group(0) @binding(1) var colormapTex: texture_2d<f32>;
@group(0) @binding(2) var colormapSampler: sampler;

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) uv: vec2f,
    @location(1) localPos: vec2f,
};

@vertex
fn vertex_main(@builtin(vertex_index) vIdx: u32) -> VertexOutput {
    // Define quad vertices: 0, 1, 2, 3 -> (0,0), (1,0), (0,1), (1,1)
    var pos = vec2f(0.0);
    if (vIdx == 1u) { pos.x = 1.0; }
    else if (vIdx == 2u) { pos.y = 1.0; }
    else if (vIdx == 3u) { pos.x = 1.0; pos.y = 1.0; }
    
    // Map to pixel position using rect
    let pixelPos = u.rect.xy + pos * u.rect.zw;
    
    // Convert to NDC
    let ndc = (pixelPos / u.canvasSize) * 2.0 - 1.0;
    
    var out: VertexOutput;
    // Flip Y for NDC
    out.position = vec4f(ndc.x, -ndc.y, 0.0, 1.0);
    out.uv = vec2f(pos.x, 0.5);  // Sample horizontally across colormap
    out.localPos = pos;
    return out;
}

fn roundedRectDistance(localPos: vec2f, size: vec2f, radius: f32) -> f32 {
    let r = max(radius, 0.0);
    let halfSize = size * 0.5;
    let q = abs(localPos - halfSize) - (halfSize - vec2f(r));
    return length(max(q, vec2f(0.0))) + min(max(q.x, q.y), 0.0) - r;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
    let size = u.rect.zw;
    let local = in.localPos * size;
    let dist = roundedRectDistance(local, size, u.radiusPx);
    if (dist > 0.0) {
        discard;
    }
    let color = textureSample(colormapTex, colormapSampler, in.uv);
    if (u.borderPx > 0.0) {
        let innerSize = size - vec2f(2.0 * u.borderPx);
        if (innerSize.x > 0.0 && innerSize.y > 0.0) {
            let innerLocal = local - vec2f(u.borderPx);
            let innerRadius = max(u.radiusPx - u.borderPx, 0.0);
            let innerDist = roundedRectDistance(innerLocal, innerSize, innerRadius);
            if (innerDist > 0.0) {
                return vec4f(u.borderColor.rgb, u.borderColor.a * u.opacity);
            }
        } else {
            return vec4f(u.borderColor.rgb, u.borderColor.a * u.opacity);
        }
    }
    return vec4f(color.rgb, u.opacity);
}
`,Gt=`// Gradient precompute. Mirrors the two fragment passes in gl/gradient.ts
// statement for statement -- same channels, same 8-corner stencil, same
// summation order, same encoding -- because the two backends must produce a
// bit-identical texture. See view/NVGradient.ts.

@group(0) @binding(0) var inputTex: texture_3d<f32>;
@group(0) @binding(1) var outputTex: texture_storage_3d<rgba8unorm, write>;
// LINEAR, clamp-to-edge: the fractional corner taps are trilinear blends.
@group(0) @binding(2) var inputSampler: sampler;

// Supplied from view/NVGradient.ts at pipeline creation.
override sobelRadius: f32;
override gradEps: f32;
override gradShift: f32;
override gradScale: f32;

fn corner(i: u32) -> vec3f {
	return vec3f(f32(i & 1u), f32((i >> 1u) & 1u), f32(i >> 2u)) * 2.0 - 1.0;
}

// Voxel-centre texture coordinate, the WebGL2 pass's fragment centre.
fn centre(pos: vec3<i32>) -> vec3f {
	return (vec3f(pos) + 0.5) / vec3f(textureDimensions(inputTex));
}

// Pass 1: 8-corner box blur of the colormapped ALPHA (monotonic in intensity
// for every LUT, unlike the colour channels) into a temp.
// 8, 8, 4 (256) rather than 8, 8, 8 (512) to meet default invocation limits.
@compute @workgroup_size(8, 8, 4)
fn blur(@builtin(global_invocation_id) id: vec3<u32>) {
	let size = vec3<i32>(textureDimensions(inputTex));
	let pos = vec3<i32>(id);
	if (pos.x >= size.x || pos.y >= size.y || pos.z >= size.z) { return; }
	let vPos = centre(pos);
	let d = sobelRadius / vec3f(size);
	var sum = 0.0;
	for (var i = 0u; i < 8u; i++) {
		sum += textureSampleLevel(inputTex, inputSampler, vPos + d * corner(i), 0.0).a;
	}
	textureStore(outputTex, pos, vec4f(sum * 0.125, 0.0, 0.0, 1.0));
}

// Pass 2: 8-corner Sobel of the blurred temp.
@compute @workgroup_size(8, 8, 4)
fn sobel(@builtin(global_invocation_id) id: vec3<u32>) {
	let size = vec3<i32>(textureDimensions(inputTex));
	let pos = vec3<i32>(id);
	if (pos.x >= size.x || pos.y >= size.y || pos.z >= size.z) { return; }
	let vPos = centre(pos);
	let d = sobelRadius / vec3f(size);
	var grad = vec3f(0.0);
	for (var i = 0u; i < 8u; i++) {
		let s = corner(i);
		grad += s * textureSampleLevel(inputTex, inputSampler, vPos + d * s, 0.0).r;
	}
	// Four taps per side: 0.25 gives the gain of one central difference at
	// this radius, which is what the magnitude encoding was tuned against.
	grad *= 0.25;

	// Guarded normalize; a flat voxel stores vec3(0.0) (encoded 0.5), which
	// the render shaders' own guarded normalize turns back into "no normal".
	let len = length(grad);
	var dir = vec3f(0.0);
	if (len > 0.0001) {
		dir = grad / len;
	}

	// Alpha carries the gradient MAGNITUDE, LOGARITHMIC in the squared
	// gradient; see view/NVGradient.ts for why a linear one is useless.
	let g2 = dot(grad, grad);
	let magnitude = (log2(g2 + gradEps) + gradShift) * gradScale;

	textureStore(outputTex, pos, vec4f(dir * 0.5 + 0.5, magnitude));
}
`,Kt=/* @__PURE__ */ new WeakMap;function qt(e){let t=Kt.get(e);if(t)return t;let n=e.createShaderModule({code:Gt}),r={sobelRadius:Te},i=(t,r)=>e.createComputePipeline({layout:`auto`,compute:{module:n,entryPoint:t,constants:r}}),a=e.createSampler({magFilter:`linear`,minFilter:`linear`,addressModeU:`clamp-to-edge`,addressModeV:`clamp-to-edge`,addressModeW:`clamp-to-edge`});return t={blurPipeline:i(`blur`,r),sobelPipeline:i(`sobel`,{...r,gradEps:Le,gradShift:xe,gradScale:Xe}),sampler:a},Kt.set(e,t),t}function Jt(e,t){let n=qt(e),r=[t.width,t.height,t.depthOrArrayLayers],[i,a,o]=r,s=GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING,c=e.createTexture({size:r,format:`rgba8unorm`,dimension:`3d`,usage:s}),l=e.createTexture({size:r,format:`rgba8unorm`,dimension:`3d`,usage:s|GPUTextureUsage.COPY_SRC}),u=e.createCommandEncoder(),d=u.beginComputePass();for(let[r,s,u]of[[n.blurPipeline,t,c],[n.sobelPipeline,c,l]])d.setPipeline(r),d.setBindGroup(0,e.createBindGroup({layout:r.getBindGroupLayout(0),entries:[{binding:0,resource:s.createView()},{binding:1,resource:u.createView()},{binding:2,resource:n.sampler}]})),d.dispatchWorkgroups(Math.ceil(i/8),Math.ceil(a/8),Math.ceil(o/4));return d.end(),e.queue.submit([u.finish()]),c.destroy(),l}async function Yt(e,t){let n=Jt(e,t);return await e.queue.onSubmittedWorkDone(),n}async function Xt(e,t){let n=e.createTexture({size:[256,1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),r=new Uint8Array(t);return e.queue.writeTexture({texture:n},r,{bytesPerRow:1024,rowsPerImage:1},[256,1]),await e.queue.onSubmittedWorkDone(),n}async function Zt(e,t,n=!1){return Xt(e,s(t,n))}async function Qt(e,t){let n=await Fe(t),r=await createImageBitmap(n),i=e.createTexture({size:[r.width,r.height,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.RENDER_ATTACHMENT}),a={source:r},o={texture:i};return e.queue.copyExternalImageToTexture(a,o,[r.width,r.height]),await e.queue.onSubmittedWorkDone(),i}async function $t(e,t){if(!t){let t=e.createTexture({size:[1,1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return e.queue.writeTexture({texture:t},new Uint8Array([255,255,255,255]),{bytesPerRow:4},[1,1]),t}return Qt(e,t)}function en(e){Kt.delete(e)}var tn=class extends o{constructor(){super(),this.pipeline=null,this.bindLayout=null,this.sampler=null,this.colorbars=[]}async init(e,t,n){this.isReady||=(this.sampler=V(e),this.bindLayout=Nt(e,GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT),this.pipeline=e.createRenderPipeline(H(e,{module:e.createShaderModule({code:Wt}),bindGroupLayouts:[this.bindLayout],format:t,msaaCount:n,depthStencil:z()})),!0)}setContentRect(e,t){this.updateContentRect(t)&&this._writeAllParams(e)}resize(e,t,n,r=0){this.setCanvasSize(t,n,r),this._writeAllParams(e)}_buildParamsData(e){let{radiusPx:t,borderPx:n}=et(e.h);return new Float32Array([this._canvasWidth,this._canvasHeight,this._opacity,t,e.x,e.y,e.w,e.h,this._borderColor[0],this._borderColor[1],this._borderColor[2],this._borderColor[3],n,0,0,0,0,0,0,0])}_writeAllParams(e){let{rects:t}=Me(this._colorbarInfos,this.getLayout());for(let n=0;n<this.colorbars.length;n++)e.queue.writeBuffer(this.colorbars[n].paramsBuffer,0,this._buildParamsData(t[n]))}async buildColorbars(e,t,n){if(!this.isReady||!this.bindLayout||!this.sampler)return;this.applyBackColor(n);for(let e of this.colorbars)e.texture.destroy(),e.paramsBuffer.destroy();this.colorbars=[],this._colorbarInfos=t;let{rects:r}=Me(t,this.getLayout());for(let n=0;n<t.length;n++){let i=e.createBuffer({size:80,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});e.queue.writeBuffer(i,0,this._buildParamsData(r[n]));let a=await Zt(e,t[n].colormapName,t[n].isInverted),o=e.createBindGroup({layout:this.bindLayout,entries:[{binding:0,resource:{buffer:i}},{binding:1,resource:a.createView()},{binding:2,resource:this.sampler}]});this.colorbars.push({texture:a,paramsBuffer:i,bindGroup:o})}}configure(e,t={}){this.applyOptions(t),this._writeAllParams(e)}draw(e,t){if(this.isReady&&this.pipeline&&this.colorbars.length!==0){t.setPipeline(this.pipeline);for(let e of this.colorbars)t.setBindGroup(0,e.bindGroup),t.draw(4)}}hasColorbar(){return this.colorbars.length>0}destroy(){for(let e of this.colorbars)e.texture.destroy(),e.paramsBuffer.destroy();this.colorbars=[],this.sampler=null,this.pipeline=null,this.bindLayout=null,this.isReady=!1}},nn=`// Slice compasses (mirrors gl/compassShader.ts).
struct Uniforms {
    mvp: mat4x4f,
    // xyz: slice normal toward the camera, w: opacity of the hidden part
    slice: vec4f,
    // The studio light in model space
    light: vec4f,
};

@group(0) @binding(0) var<uniform> u: Uniforms;

struct VertexOutput {
    // The last pass tests for equal depth
    @builtin(position) @invariant position: vec4f,
    @location(0) color: vec3f,
    @location(1) normal: vec3f,
    @location(2) height: f32,
};

@vertex
fn vertex_main(
    @location(0) position: vec3f,
    @location(1) normal: vec3f,
    @location(2) color: vec4f
) -> VertexOutput {
    var out: VertexOutput;
    out.color = color.rgb;
    out.normal = normal;
    out.height = dot(u.slice.xyz, position);
    out.position = u.mvp * vec4f(position, 1.0);
    return out;
}

// Clears the scene's depth behind the compass
@vertex
fn vertex_reset(@location(0) position: vec3f) -> @builtin(position) vec4f {
    let p = u.mvp * vec4f(position, 1.0);
    return vec4f(p.xy, 1.0, 1.0);
}

// The pass's pipelines all need its color target, even to write only depth
@fragment
fn fragment_reset() {}

fn shade(in: VertexOutput, alpha: f32) -> vec4f {
    return vec4f(studio_shade(in.color, in.normal, u.light.xyz), alpha);
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
    if (in.height < 0.0) { discard; }
    return shade(in, 1.0);
}

@fragment
fn fragment_hidden(in: VertexOutput) -> @location(0) vec4f {
    if (in.height >= 0.0) { discard; }
    return shade(in, u.slice.w);
}
`,rn=`// 20260131: disable clip_distances: not yet supported by Safari
// 20260131 enable clip_distances;

struct Params {
  mvpMtx: mat4x4f,
  normMtx: mat4x4f,
  clipPlane: vec4f,
  opacity: f32,
  // Phong/flat material (meshMaterial.ts); other shaders keep their own.
  ambient: f32,
  specular: f32,
  shininess: f32,
  crosscutMM: vec4f,
  // crosscut2 planes (see crosscutPlanes): columns 0-2 = [n, d],
  // column 3 = [tileWidthPx, tileHeightPx, lineWidthPx, planeCount].
  ccPlanes: mat4x4f,
};

@group(0) @binding(0) var<uniform> params: Params;
// crosscut2 only: the interleaved vertex buffer read as words (position
// f32x3, normal f32x3, color unorm8x4; 7 words per vertex), the index buffer
// in cluster order, and this tile's list of clusters crossing a plane.
@group(1) @binding(0) var<storage, read> vertWords: array<u32>;
@group(1) @binding(1) var<storage, read> triIdx: array<u32>;
@group(1) @binding(2) var<storage, read> clusterList: array<u32>;
// Set from CLUSTER_SIZE / PLANE_SHIFT in mesh/triangleClusters.ts when the
// pipeline is built.
override clusterSize: u32 = 64u;
override planeShift: u32 = 30u;

struct VertexInput {
  @location(0) position: vec3f,
  @location(1) normal: vec3f,
  @location(2) color: vec4f, 
};

struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) vClr: vec4f,
  @location(1) vN: vec3f,
  @location(2) vP: vec3f,
  // 20260131 @builtin(clip_distances) clip_dist: array<f32, 1>,
};

struct FragmentInput {
  @builtin(position) position: vec4f,
  @location(0) vClr: vec4f,
  @location(1) vN: vec3f,
};

struct CrosscutFragmentInput {
  @builtin(position) position: vec4f,
  @location(0) vClr: vec4f,
  @location(1) vN: vec3f,
  @location(2) vP: vec3f,
};

// Flat-interpolated variants for flat shading (provoking vertex, no interpolation)
struct FlatVertexOutput {
  @builtin(position) position: vec4f,
  @location(0) @interpolate(flat) vClr: vec4f,
  @location(1) @interpolate(flat) vN: vec3f,
};

struct FlatFragmentInput {
  @builtin(position) position: vec4f,
  @location(0) @interpolate(flat) vClr: vec4f,
  @location(1) @interpolate(flat) vN: vec3f,
};

@vertex
fn vertex_main(vert: VertexInput) -> VertexOutput {
  var out: VertexOutput;

  out.position = params.mvpMtx * vec4f(vert.position, 1.0);
  let worldNormal = normalize((params.normMtx * vec4f(vert.normal, 0.0)).xyz);
  out.vN = worldNormal;
  out.vClr = vec4f(vert.color.rgb, params.opacity);
  out.vP = vert.position;

  // Dynamic clipping logic
  // If the normal (x,y,z) has length > 0, calculate the dot product.
  // Otherwise, set clip_dist to 1.0 (everything is "inside").
  /* 20260131
  let planeNormal = params.clipPlane.xyz;
  if (length(planeNormal) > 0.0) {
    out.clip_dist[0] = dot(vert.position, planeNormal) + params.clipPlane.w;
  } else {
    out.clip_dist[0] = 1.0; 
  }
  */
  return out;
}

@vertex
fn vertex_flat(vert: VertexInput) -> FlatVertexOutput {
  var out: FlatVertexOutput;
  out.position = params.mvpMtx * vec4f(vert.position, 1.0);
  let worldNormal = normalize((params.normMtx * vec4f(vert.normal, 0.0)).xyz);
  out.vN = worldNormal;
  out.vClr = vec4f(vert.color.rgb, params.opacity);
  return out;
}

// --- FRAGMENT SHADERS ---

@fragment
fn fragment_flat(in: FlatFragmentInput) -> @location(0) vec4f {
  let n = normalize(in.vN);
  let r = vec3f(0.0, 0.0, 1.0);
  let l = normalize(vec3f(0.0, 10.0, 5.0));
  let lightNormDot = dot(n, l);
  let ambient = in.vClr.rgb * params.ambient;
  let diffuse = max(lightNormDot, 0.0) * in.vClr.rgb * 0.5;
  let s = params.specular * pow(max(dot(reflect(-l, n), r), 0.0), params.shininess);
  return vec4f(ambient + diffuse + s, in.vClr.a);
}

@fragment
fn fragment_phong(in: FragmentInput) -> @location(0) vec4f {
  let r = vec3f(0.0, 0.0, 1.0);
  let n = normalize(in.vN);
  let l = normalize(vec3f(0.0, 10.0, 5.0));
  let lightNormDot = dot(n, l);
  let ambient = in.vClr.rgb * params.ambient;
  let diffuse = max(lightNormDot, 0.0) * in.vClr.rgb * 0.5;
  let s = params.specular * pow(max(dot(reflect(-l, n), r), 0.0), params.shininess);
  return vec4f(ambient + diffuse + s, in.vClr.a);
}

@fragment
fn fragment_silhouette(in: FragmentInput) -> @location(0) vec4f {
  let edge0 = 0.1;
  let edge1 = 0.25;
  let viewDir = vec3f(0.0, 0.0, 1.0);
  let n = normalize(in.vN);
  let cosTheta = abs(dot(n, viewDir));
  let alpha = 1.0 - smoothstep(edge0, edge1, cosTheta);
  if (alpha <= 0.0) {
    discard;
  }
  return vec4f(0.0, 0.0, 0.0, in.vClr.a * alpha);
}

@fragment
fn fragment_rim(in: FragmentInput) -> @location(0) vec4f {
  let thresh = 0.4;
  let viewDir = vec3f(0.0, 0.0, 1.0);
  let n = normalize(in.vN);
  let cosTheta = abs(dot(n, viewDir));
  let edgeWidth = 0.05;
  let d = smoothstep(thresh - edgeWidth, thresh + edgeWidth, cosTheta) * in.vClr.rgb;
  return vec4f(d, in.vClr.a);
}

@fragment
fn fragment_crevice(in: FragmentInput) -> @location(0) vec4f {
  let n = normalize(in.vN);
  let dx = dpdx(n);
  let dy = dpdy(n);
  let xneg = n - dx;
  let xpos = n + dx;
  let yneg = n - dy;
  let ypos = n + dy;
  let depth = length(in.position.xyz);
  var curv = (cross(xneg, xpos).y - cross(yneg, ypos).x) / depth;
  curv = 1.0 - (curv + 0.5);
  curv = clamp(curv, 0.0, 1.0);
  curv = pow(curv, 0.5);
  let r = vec3f(0.0, 0.0, 1.0);
  let ambient = 0.6;
  let diffuse = 0.6;
  let specular = 0.2;
  let shininess = 10.0;
  let lightPosition = vec3f(0.0, 10.0, 2.0);
  let l = normalize(lightPosition);
  let lightNormDot = dot(n, l);
  let a = in.vClr.rgb * ambient * curv;
  let d = max(lightNormDot, 0.0) * in.vClr.rgb * diffuse;
  let s = specular * pow(max(dot(reflect(-l, n), r), 0.0), shininess);
  return vec4f(a + d + s, in.vClr.a);
}

@fragment
fn fragment_matte(in: FragmentInput) -> @location(0) vec4f {
  let ambient = 0.35;
  let diffuse = 0.6;
  let n = normalize(in.vN);
  let lightPosition = vec3f(0.0, 7.0, 5.0);
  let l = normalize(lightPosition);
  let lightNormDot = dot(n, l);
  let a = in.vClr.rgb * ambient;
  let d = max(lightNormDot, 0.0) * in.vClr.rgb * diffuse;
  return vec4f(a + d, in.vClr.a);
}

// Surf Ice's default mesh shader, (c) 2010 Martins Upitis, BSD-2-Clause, with its
// default settings. Diffuse light is a spherical harmonic fit to the Old Town
// Square environment map: Ramamoorthi & Hanrahan, "An Efficient Representation
// for Irradiance Environment Maps", SIGGRAPH 2001.
const C1 = 0.429043;
const C2 = 0.511664;
const C3 = 0.743125;
const C4 = 0.886227;
const C5 = 0.247708;
const L00 = vec3f(0.871297, 0.875222, 0.864470);
const L1m1 = vec3f(0.175058, 0.245335, 0.312891);
const L10 = vec3f(0.034675, 0.036107, 0.037362);
const L11 = vec3f(-0.004629, -0.029448, -0.048028);
const L2m2 = vec3f(-0.120535, -0.121160, -0.117507);
const L2m1 = vec3f(0.003242, 0.003624, 0.007511);
const L20 = vec3f(-0.028667, -0.024926, -0.020998);
const L21 = vec3f(-0.077539, -0.086325, -0.091591);
const L22 = vec3f(-0.161784, -0.191783, -0.219152);

fn irradiance(dir: vec3f) -> vec3f {
  let n = vec3f(dir.x, dir.z, -dir.y); // the light map's axes
  return C1 * L22 * (n.x * n.x - n.y * n.y) + C3 * L20 * n.z * n.z
    + C4 * L00 - C5 * L20
    + 2.0 * C1 * (L2m2 * n.x * n.y + L21 * n.x * n.z + L2m1 * n.y * n.z)
    + 2.0 * C2 * (L11 * n.x + L1m1 * n.y + L10 * n.z);
}

@fragment
fn fragment_harmonics(in: FragmentInput) -> @location(0) vec4f {
  let v = vec3f(0.0, 0.0, 1.0);
  let l = vec3f(0.0, 0.422618, 0.906308); // 25 degrees above the viewer
  let n = normalize(in.vN);
  let d = in.vClr.rgb * irradiance(-reflect(n, l));
  let s = 0.25 * pow(max(dot(n, normalize(l + v)), 0.0), 400.0);
  let edge = min(1.0, 1.0 + 0.05 * (max(dot(n, v), 0.0) - 0.5));
  return vec4f((d + s) * edge, in.vClr.a);
}

// Wrapped diffuse light keeps shading past the terminator, and the light never
// exceeds 1, so vertex colors neither clip nor shift hue.
@fragment
fn fragment_studio(in: FragmentInput) -> @location(0) vec4f {
  let l = vec3f(0.0, 0.422618, 0.906308); // 25 degrees above the viewer
  return vec4f(studio_shade(in.vClr.rgb, in.vN, l), in.vClr.a);
}

fn stepmix(a: f32, b: f32, E: f32, x: f32) -> f32 {
  return mix(a, b, smoothstep(a - E, a + E, x));
}

@fragment
fn fragment_toon(in: FragmentInput) -> @location(0) vec4f {
  let r = vec3f(0.0, 0.0, 1.0);
  let ambient = 0.3;
  let diffuse = 0.6;
  let specular = 0.5;
  let shininess = 50.0;
  let n = normalize(in.vN);
  let lightPosition = vec3f(0.0, 10.0, 5.0);
  let l = normalize(lightPosition);
  var df = max(0.0, dot(n, l));
  var sf = pow(max(dot(reflect(-l, n), r), 0.0), shininess);
  const A = 0.1;
  const B = 0.3;
  const C = 0.6;
  const D = 1.0;
  let E_df = fwidth(df);
  if (df > A - E_df && df < A + E_df) {
    df = stepmix(A, B, E_df, df);
  } else if (df > B - E_df && df < B + E_df) {
    df = stepmix(B, C, E_df, df);
  } else if (df > C - E_df && df < C + E_df) {
    df = stepmix(C, D, E_df, df);
  } else if (df < A) {
    df = 0.0;
  } else if (df < B) {
    df = B;
  } else if (df < C) {
    df = C;
  } else {
    df = D;
  }
  let E_sf = fwidth(sf);
  if (sf > 0.5 - E_sf && sf < 0.5 + E_sf) {
    sf = smoothstep(0.5 - E_sf, 0.5 + E_sf, sf);
  } else {
    sf = step(0.5, sf);
  }
  let a = in.vClr.rgb * ambient;
  let d = df * in.vClr.rgb * diffuse;
  return vec4f(a + d + (specular * sf), in.vClr.a);
}

@fragment
fn fragment_vertexColor(in: FragmentInput) -> @location(0) vec4f {
  return in.vClr;
}

@fragment
fn fragment_outline(in: FragmentInput) -> @location(0) vec4f {
  let r = vec3f(0.0, 0.0, 1.0);
  let ambient = 0.3;
  let diffuse = 0.6;
  let specular = 0.25;
  let shininess = 10.0;
  let penWidth = 0.6;
  let n = normalize(in.vN);
  let lightPosition = vec3f(0.0, 10.0, 5.0);
  let l = normalize(lightPosition);
  let lightNormDot = dot(n, l);
  let view = abs(dot(n, r));
  if (penWidth < view) {
    discard;
  }
  let a = in.vClr.rgb * ambient;
  let d = max(lightNormDot, 0.0) * in.vClr.rgb * diffuse;
  let s = specular * pow(max(dot(reflect(l, n), r), 0.0), shininess);
  return vec4f(a + d + s, in.vClr.a);
}

@fragment
fn fragment_crosscut(in: CrosscutFragmentInput) -> @location(0) vec4f {
  let LINE_WIDTH_PX = params.ccPlanes[3].z;
  if (LINE_WIDTH_PX <= 0.0) {
    discard; // smoothstep(0, 0, x) is undefined
  }
  let TILT_STRENGTH = 1.0;
  let d = in.vP - params.crosscutMM.xyz;
  let ad = abs(d);
  let fd = fwidth(in.vP);
  let minDist = min(ad.x, min(ad.y, ad.z));
  if (minDist > params.crosscutMM.w) {
    discard;
  }
  let tiltX = length(fd.yz);
  let tiltY = length(fd.xz);
  let tiltZ = length(fd.xy);
  let tfX = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltX), 0.0, 1.0);
  let tfY = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltY), 0.0, 1.0);
  let tfZ = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltZ), 0.0, 1.0);
  let halfWidth = vec3f(
    (LINE_WIDTH_PX * 0.5) * fd.x * tfX,
    (LINE_WIDTH_PX * 0.5) * fd.y * tfY,
    (LINE_WIDTH_PX * 0.5) * fd.z * tfZ
  );
  let edgeA = 1.0 - smoothstep(vec3f(0.0), halfWidth, ad);
  let edgeAlpha = max(edgeA.x, max(edgeA.y, edgeA.z));
  if (edgeAlpha <= 1e-4) {
    discard;
  }
  return vec4f(in.vClr.rgb, in.vClr.a * edgeAlpha);
}

// Crosscut2: the mesh outline where it meets the displayed voxel plane(s).
// Mirrors meshVertCrosscut2 in gl/meshShader.ts: one instance per triangle
// of each cluster that crosses a plane (mesh/triangleClusters.ts), six
// vertices each; the vertex stage intersects the triangle with the plane and
// expands the segment into a screen-space quad, or collapses it when the
// triangle misses. Edge-on surfaces (no fragments of their own) still get an
// outline.
struct Crosscut2Output {
  @builtin(position) position: vec4f,
  @location(0) vClr: vec4f,
  @location(1) vEdgePx: f32,
  @location(2) @interpolate(flat) vHalfPx: f32,
};

fn crosscut2Vertex(idx: u32) -> vec3f {
  let w = idx * 7u;
  return bitcast<vec3f>(vec3u(vertWords[w], vertWords[w + 1u], vertWords[w + 2u]));
}

fn crosscut2Color(idx: u32) -> vec4f {
  return unpack4x8unorm(vertWords[idx * 7u + 6u]);
}

@vertex
fn vertex_crosscut2(
  @builtin(vertex_index) corner: u32,
  @builtin(instance_index) inst: u32,
) -> Crosscut2Output {
  var out: Crosscut2Output;
  out.position = vec4f(2.0, 2.0, 2.0, 1.0);
  out.vClr = vec4f(0.0);
  out.vEdgePx = 0.0;
  out.vHalfPx = 0.0;
  let entry = clusterList[inst / clusterSize];
  // Indices are padded to whole clusters, so every tri is in range.
  let tri = (entry & ((1u << planeShift) - 1u)) * clusterSize + inst % clusterSize;
  let pl = params.ccPlanes[entry >> planeShift];
  let i0 = triIdx[tri * 3u];
  let i1 = triIdx[tri * 3u + 1u];
  let i2 = triIdx[tri * 3u + 2u];
  var p = array<vec3f, 3>(crosscut2Vertex(i0), crosscut2Vertex(i1), crosscut2Vertex(i2));
  var c = array<vec4f, 3>(crosscut2Color(i0), crosscut2Color(i1), crosscut2Color(i2));
  let s = vec3f(dot(pl.xyz, p[0]), dot(pl.xyz, p[1]), dot(pl.xyz, p[2])) - pl.w;
  // Half-open side test (s >= 0) yields exactly 0 or 2 crossed edges.
  var hit: array<vec3f, 2>;
  var hitClr: array<vec4f, 2>;
  var n = 0u;
  for (var e = 0u; e < 3u; e++) {
    let f = (e + 1u) % 3u;
    if ((s[e] >= 0.0) != (s[f] >= 0.0)) {
      let t = s[e] / (s[e] - s[f]);
      hit[n] = mix(p[e], p[f], t);
      hitClr[n] = mix(c[e], c[f], t);
      n++;
    }
  }
  if (n < 2u) {
    return out;
  }
  let halfVp = 0.5 * params.ccPlanes[3].xy;
  let a = params.mvpMtx * vec4f(hit[0], 1.0);
  let b = params.mvpMtx * vec4f(hit[1], 1.0);
  let sa = a.xy / a.w * halfVp;
  let sb = b.xy / b.w * halfVp;
  let d = sb - sa;
  let len = length(d);
  var dir = vec2f(1.0, 0.0);
  if (len > 1e-6) {
    dir = d / len;
  }
  let nrm = vec2f(-dir.y, dir.x);
  // Quad corners as two triangles: (0,1,2) (2,1,3) over A-/A+/B-/B+.
  var quad = array<u32, 6>(0u, 1u, 2u, 2u, 1u, 3u);
  let q = quad[corner];
  let atB = q >= 2u;
  var side = 1.0;
  if (q == 0u || q == 2u) {
    side = -1.0;
  }
  let halfPx = 0.5 * params.ccPlanes[3].z;
  let extent = halfPx + 1.0; // one pixel fringe for antialiasing
  // Square caps (extend by the half width) close the joins between segments.
  var px = sa - dir * halfPx;
  var clr = hitClr[0];
  if (atB) {
    px = sb + dir * halfPx;
    clr = hitClr[1];
  }
  px += nrm * side * extent;
  // Mid-depth; depth is not tested (WebGL2 uses 0.0, its [-1, 1] middle).
  out.position = vec4f(px / halfVp, 0.5, 1.0);
  out.vClr = vec4f(clr.rgb, params.opacity);
  out.vEdgePx = side * extent;
  out.vHalfPx = halfPx;
  return out;
}

@fragment
fn fragment_crosscut2(in: Crosscut2Output) -> @location(0) vec4f {
  let alpha = clamp(in.vHalfPx + 0.5 - abs(in.vEdgePx), 0.0, 1.0);
  if (alpha <= 0.0) {
    discard;
  }
  return vec4f(in.vClr.rgb, in.vClr.a * alpha);
}
`,an=`
fn studio_shade(rgb: vec3f, n: vec3f, l: vec3f) -> vec3f {
  let ambient = 0.6;
  let diffuse = 0.4;
  let wrapped = 0.5 + 0.5 * dot(normalize(n), l);
  return rgb * (ambient + diffuse * wrapped);
}
`,on=`${an}${rn}`;function sn(e,t,n={}){let{shaderType:r=`phong`}=n,i=nt(t),a=e.createBuffer({size:i.byteLength,usage:GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST|GPUBufferUsage.STORAGE,mappedAtCreation:!0});new Uint8Array(a.getMappedRange()).set(new Uint8Array(i)),a.unmap();let o=M(t),s=e.createBuffer({size:o.byteLength,usage:GPUBufferUsage.INDEX,mappedAtCreation:!0});return new Uint32Array(s.getMappedRange()).set(o),s.unmap(),{vertexBuffer:a,indexBuffer:s,uniformBuffer:e.createBuffer({size:32768,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),indexCount:o.length,bindGroup:null,alignedMeshSize:256,shaderType:r}}function cn(e,t,n){if(!n.vertexBuffer)return!1;let r=t.positions.length/3*28;return n.vertexBuffer.size===r&&(e.queue.writeBuffer(n.vertexBuffer,0,N(n,t)),!0)}function G(e,t,n,r,i=`fragment_phong`,a=`depth24plus`,o=`vertex_main`,s=`less`,c=!0,l=`back`){let u=e.createShaderModule({code:on});return e.createRenderPipeline({layout:r,vertex:{module:u,entryPoint:o,buffers:[at]},fragment:{module:u,entryPoint:i,targets:[{format:t,blend:{color:{srcFactor:`src-alpha`,dstFactor:`one-minus-src-alpha`},alpha:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`}}}]},depthStencil:{depthWriteEnabled:c,depthCompare:s,format:a},primitive:{topology:`triangle-list`,cullMode:l},multisample:{count:n}})}function ln(e,t,n,r,i=`depth24plus`){let a=e.createShaderModule({code:on});return e.createRenderPipeline({layout:r,vertex:{module:a,entryPoint:`vertex_crosscut2`,constants:{clusterSize:64,planeShift:30}},fragment:{module:a,entryPoint:`fragment_crosscut2`,targets:[{format:t,blend:{color:{srcFactor:`src-alpha`,dstFactor:`one-minus-src-alpha`},alpha:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`}}}]},depthStencil:{depthWriteEnabled:!1,depthCompare:`always`,format:i},primitive:{topology:`triangle-list`,cullMode:`none`},multisample:{count:n}})}var un=/* @__PURE__ */ new WeakMap,dn=/* @__PURE__ */ new WeakSet,fn=/* @__PURE__ */ new WeakSet;function pn(e,t,n,r,i){let a=r.vertexBuffer;if(!a||dn.has(r))return null;let o=ve(n);if(o.clusterCount===0)return null;let s=e.limits.maxStorageBufferBindingSize,c=o.clusterCount*64*12;if(a.size>s||c>s)return dn.add(r),h.warn(`crosscut2: mesh exceeds maxStorageBufferBindingSize`),null;let l=un.get(r);if(l&&l.clusters===o&&l.regions>=i)return l;let u=e.limits.minStorageBufferOffsetAlignment,d=Math.ceil(o.entries.byteLength/u)*u,f=Math.max(i,4);if(d*f>e.limits.maxBufferSize)return fn.has(r)||(fn.add(r),h.warn(`crosscut2: mesh is too large for this many tiles`)),null;let p=l?.triBuffer;if(!p||l?.clusters!==o){p?.destroy();let t=tt(M(n),o.order);p=e.createBuffer({size:t.byteLength,usage:GPUBufferUsage.STORAGE,mappedAtCreation:!0}),new Uint32Array(p.getMappedRange()).set(t),p.unmap()}l?.listBuffer.destroy();let m=e.createBuffer({size:d*f,usage:GPUBufferUsage.STORAGE|GPUBufferUsage.COPY_DST}),g=e.createBindGroup({layout:t,entries:[{binding:0,resource:{buffer:a}},{binding:1,resource:{buffer:p}},{binding:2,resource:{buffer:m,size:d}}]});return l={clusters:o,triBuffer:p,listBuffer:m,regionBytes:d,regions:f,bindGroup:g},un.set(r,l),l}function mn(e,t,n,r,i,a,o,s){if(a[14]<=0)return;let c=pn(e,n,r,i,s);if(!c)return;let l=rt(c.clusters,a);if(l.length===0)return;let u=o*c.regionBytes;e.queue.writeBuffer(c.listBuffer,u,l),t.setBindGroup(1,c.bindGroup,[u]),t.draw(6,l.length*64)}function hn(e){let t=un.get(e);t?.triBuffer.destroy(),t?.listBuffer.destroy(),un.delete(e)}function gn(e){hn(e),e.vertexBuffer&&=(e.vertexBuffer.destroy(),null),e.indexBuffer&&=(e.indexBuffer.destroy(),null),e.uniformBuffer&&=(e.uniformBuffer.destroy(),null),e.bindGroup&&=null}var _n=256,vn=class extends T{constructor(...e){super(...e),this.pipelines=[],this.bindLayout=null,this.bindGroup=null,this.vertexBuffer=null,this.slotBuf=new U(`uniform`)}async init(e,t,r){if(this.isReady)return;this.bindLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{type:`uniform`,hasDynamicOffset:!0}}]});let i=e.createShaderModule({code:`${an}${nn}`}),a=H(e,{module:i,bindGroupLayouts:[this.bindLayout],format:t,msaaCount:r,primitive:{topology:`triangle-list`},buffers:[at]}),o=e=>({depthWriteEnabled:!0,depthCompare:e,format:`depth24plus`}),s=[{format:t,writeMask:0}],c={module:i,entryPoint:`fragment_hidden`};this.pipelines=[{...a,vertex:{...a.vertex,entryPoint:`vertex_reset`},fragment:{module:i,entryPoint:`fragment_reset`,targets:s},depthStencil:o(`always`)},{...a,depthStencil:o(`less`)},{...a,fragment:{...c,targets:s},depthStencil:o(`less`)},{...a,fragment:{...c,targets:a.fragment?.targets??[]},depthStencil:o(`equal`)}].map(t=>e.createRenderPipeline(t));let l=n();this.vertexBuffer=e.createBuffer({size:l.byteLength,usage:GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST}),e.queue.writeBuffer(this.vertexBuffer,0,l),this.isReady=!0}draw(e,t,n){if(!this.isReady||!this.bindLayout||!this.vertexBuffer||n.length===0)return;let r=n.length*_n;(this.slotBuf.ensure(e,r)||!this.bindGroup)&&(this.bindGroup=e.createBindGroup({layout:this.bindLayout,entries:[{binding:0,resource:{buffer:this.slotBuf.buffer,size:96}}]}));let i=this.slotBuf.buffer;t.setVertexBuffer(0,this.vertexBuffer);for(let[r,{rect:a,uniforms:o}]of n.entries()){e.queue.writeBuffer(i,r*_n,o),t.setViewport(a[0],a[1],a[2],a[3],0,1),t.setBindGroup(0,this.bindGroup,[r*_n]);for(let e of this.pipelines)t.setPipeline(e),t.draw(this.vertexBuffer.size/28)}}destroy(){this.vertexBuffer?.destroy(),this.slotBuf.destroy(),this.vertexBuffer=null,this.bindGroup=null,this.bindLayout=null,this.pipelines=[],this.isReady=!1}},yn=2408;function bn(e){return Math.min(Math.max(0,Math.trunc(e)),15)}function xn(e){return bn(e)*yn}var Sn=class extends T{constructor(...e){super(...e),this.device=null,this.cylinders=[],this._cache=new S(16),this._uniformScratch=/* @__PURE__ */ new Float32Array(60)}init(e,t){this.device=e,this.destroy();let n=E();for(let r=0;r<6;r++){let r=e.createBuffer({size:yn*16,usage:GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST}),i=e.createBuffer({size:n.byteLength,usage:GPUBufferUsage.INDEX|GPUBufferUsage.COPY_DST});e.queue.writeBuffer(i,0,n.buffer,n.byteOffset,n.byteLength);let a=e.createBuffer({size:32768,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),o=e.createBindGroup({layout:t,entries:[{binding:0,resource:{buffer:a,size:240}}]});this.cylinders.push({vertexBuffer:r,indexBuffer:i,uniformBuffer:a,bindGroup:o,indexCount:n.length,alignedMeshSize:256})}this.isReady=!0}update(e,t,n=0){let r=this.device;if(!r||!this.isReady)return;let i=bn(n),a=i*yn;this._cache.update(e,t,i,(e,t)=>{r.queue.writeBuffer(this.cylinders[e].vertexBuffer,a,t)})}getCylinders(){return this.cylinders}draw(e,t,n,r,i,a,o,s=0){this.drawXRay(e,t,n,r,i,a,o,1,s)}drawXRay(e,t,n,r,i,a,o,s,c=0){if(!this.isReady)return;let l=this.cylinders,u=xn(c),d=this._uniformScratch;d.set(r,0),d.set(i,16),d[36]=s,d.set(Ze({}),37),t.setPipeline(n);for(let n=0;n<l.length;n++){if(D(n,o))continue;let r=l[n];if(!r.bindGroup||!r.vertexBuffer||!r.indexBuffer)continue;let i=Math.trunc(a*r.alignedMeshSize);e.queue.writeBuffer(r.uniformBuffer,i,d),t.setBindGroup(0,r.bindGroup,[i]),t.setVertexBuffer(0,r.vertexBuffer,u),t.setIndexBuffer(r.indexBuffer,`uint32`),t.drawIndexed(r.indexCount)}}destroy(){for(let e of this.cylinders)e.vertexBuffer.destroy(),e.indexBuffer.destroy(),e.uniformBuffer.destroy();this.cylinders=[],this._cache.reset(),this.isReady=!1}},Cn=`
// PAQD easing: piecewise-linear alpha from the primary label's probability,
// with volumePaqdUniforms as [t0, t1, y1, y2]. Shared across render, depth
// pick, and 2D slice shaders. Mirrors paqdEaseAlpha in gl/volumeShaderLib.ts.
fn paqdEaseAlpha(alpha: f32, u: vec4f) -> f32 {
    let t0 = u[0];
    let t1 = 0.5 * (u[0] + u[1]);
    let t2 = u[1];
    let y0 = 0.0;
    let y1 = abs(u[2]);
    let y2 = abs(u[3]);
    if (alpha <= t0) { return y0; }
    if (alpha <= t1) { return mix(y0, y1, (alpha - t0) / (t1 - t0)); }
    if (alpha <= t2) { return mix(y1, y2, (alpha - t1) / (t2 - t1)); }
    return y2;
}
`,wn=`
// Display gamma on a classified colour. Alpha is untouched so occlusion and
// thresholding stay invariant; e = 1 is an exact no-op.
fn applyGamma(rgb: vec3f, e: f32) -> vec3f {
    if (e == 1.0) { return rgb; }
    return pow(max(rgb, vec3f(0.0)), vec3f(e));
}
`,Tn=`
const MAX_CLIP_PLANES: i32 = ${P.MAX_CLIP_PLANES};

struct Params {
    mvpMtx: mat4x4<f32>,
    normMtx: mat4x4<f32>,
    matRAS: mat4x4<f32>,
    volScale: vec4f,
    rayDir: vec4f,
    gradientAmount: f32,
    numVolumes: f32,
    isClipCutaway: f32,
    // 1.0 when this draw is an independent hi-res overlay chunk cube (skip the
    // clip-surface/AO/matcap base treatment, composite as a translucent layer);
    // 0.0 for normal base/non-chunked draws. (Formerly the unused numPaqd.)
    overlayLayerMode: f32,
    clipPlaneColor: vec4f,
    clipPlanes: array<vec4f, ${P.MAX_CLIP_PLANES}>,
    paqdUniforms: vec4f,
    earlyTermination: f32,
    // 1.0 to clip the overlay/PAQD/drawing passes with the base (else they ignore
    // the clip plane). Sits in what was implicit padding before _pad0 (WGSL aligns
    // the following vec3f to 16 bytes), so the struct size and all later vec4f
    // offsets are unchanged.
    clipPlaneOverlay: f32,
    // Cross-fade weight in [0,1] for a streaming chunk: the final premultiplied
    // color is multiplied by this so a freshly-resident fine chunk dissolves in
    // over the coarse floor instead of popping. 1.0 for every non-fading draw.
    // Lives in what was _pad0's first lane, so struct size/offsets are unchanged.
    fadeAlpha: f32,
    // Volume render mode: 0 = composite (OVER), 1 = maximum-intensity
    // projection, 2 = orthogonal slices. Sits in the implicit padding f32
    // between fadeAlpha and the 8-byte-aligned _pad0, so struct size and all
    // later offsets are unchanged. Test it with isRenderMode(), never \`> 0.5\`.
    renderMode: f32,
    // 0 = hardware trilinear, 1 = tricubic B-spline reconstruction in the
    // background fine pass. Occupies what was _pad0's first lane, so the struct
    // size and every later offset are unchanged.
    cubicFilter: f32,
    // Display gamma exponent for the classified RGB (alpha untouched, so the
    // ray's occlusion is unchanged). Already inverted on the CPU: the shader
    // does pow(rgb, invGamma), where invGamma = 1 / scene.gamma, so gamma > 1
    // brightens. 1.0 is a strict no-op. Occupies what was _pad0, so the struct
    // size and every later offset are unchanged.
    invGamma: f32,
    // Multiplier on this brick's step-size opacity exponent, compensating the
    // fact that a coarse voxel is not homogeneous (so its true transmittance is
    // lower than the homogeneous approximation the step correction assumes).
    // 1.0 is a strict no-op and is the default. Occupies the first of the two
    // implicit padding lanes before the 16-byte-aligned volumeTexDimsFull, so
    // the struct size and every later offset are unchanged. Mirrors
    // lodOpacityScale in gl/renderShader.ts.
    lodOpacityScale: f32,
    // The background volume's own \`opacity\`, scaling every background sample's
    // alpha. The 2D slice shader honours it as a plain uniform. Here a single
    // full-volume draw scales the ACCUMULATED premultiplied result once, giving
    // the same linear fade as the 2D tiles and leaving the depth write and
    // clip-surface shading opacity-independent; chunked draws still scale each
    // sample, because their per-chunk fragments composite with OVER and a
    // per-chunk scale would compound. See gl/renderShader.ts for the full note.
    // Overlays do not use it: their opacity is baked into the overlay texture's
    // alpha by the orient pass. 1.0 is the default and a strict no-op. Occupies the last
    // implicit padding lane before the 16-byte-aligned volumeTexDimsFull, so
    // the struct size and every later offset are unchanged. Mirrors
    // backOpacity in gl/renderShader.ts. The depth-pick shader shares this
    // struct but never reads the field: a pick reads geometry, not colour.
    backOpacity: f32,
    // Tiled-volume fields. Pass-through values for non-chunked volumes:
    //   volumeTexDimsFull = textureDimensions(volume, 0)
    //   chunkSubOrigin    = (0,0,0)
    //   chunkSubSize      = (1,1,1)
    //   dataOriginTexFrac = (0,0,0)
    //   dataSizeTexFrac   = (1,1,1)
    // The vertex shader scales the unit cube into the chunk texture footprint
    // (data plus halo) so separately-rasterized chunk cubes overlap by their
    // halo. The fragment shader then clips ray marching back to the chunk's
    // owned data sub-cube and remaps samples into [dataOrigin, dataOrigin+dataSize],
    // letting trilinear sampling pull from halo voxels without double-counting them.
    // Four trailing .w lanes below are not padding: chunkSubOrigin.w,
    // chunkSubSize.w and dataOriginTexFrac.w carry the crosshair planes for
    // RENDER_MODE_SLICES (see sliceFrac()), and dataSizeTexFrac.w carries
    // isAlphaClipDark (see alphaClipDark()).
    volumeTexDimsFull: vec4f,
    chunkSubOrigin: vec4f,
    chunkSubSize: vec4f,
    dataOriginTexFrac: vec4f,
    dataSizeTexFrac: vec4f,
    // Full-volume voxel dims at this brick's source pyramid level, used only for
    // the ray-march step density so a coarse multi-LOD brick steps at its own
    // resolution. Equals volumeTexDimsFull for single-level/non-chunked draws.
    // .w carries samples per voxel along the ray in the fine march. Above 1 it
    // oversamples and converges the ray integral; it does NOT remove concentric
    // "wood grain" banding on smooth structures (measured ring contrast is flat
    // from 1 to 4, because the banding is in the integrand, not the sampling of
    // it). It rides in what was pad, so the struct size and every offset are
    // unchanged.
    rayStepTexVox: vec4f,
    // Which stencil the overlay and drawing passes estimate their own gradient
    // with: LAYER_GRAD_CENTRAL | LAYER_GRAD_BLOB | LAYER_GRAD_SOBEL8. The
    // background volume reads a precomputed gradient texture and ignores this.
    // A trailing f32: the struct's 16-byte alignment absorbs it, so every
    // offset above is unchanged and the uniform slot does not grow. Mirrors
    // layerGradMode in gl/renderShader.ts. The depth-pick shader shares this
    // struct but never reads the field -- a pick reads geometry, not shading.
    layerGradMode: f32,
    // Background-volume gradient opacity and silhouette (Fresnel rim), both 0
    // when off. gradientOpacity scales each background sample's alpha by
    // magnitude^(gradientOpacity*8) -- the analytic form of the old NiiVue's
    // 192-entry LUT, which sampled exactly that function -- and silhouette
    // scales it by (1-|dot(normal,rayDir)|)^silhouette with a cull above
    // 1-silhouette. Both read the PRECOMPUTED gradient texture (rgb = direction,
    // a = magnitude), so they apply to the background pass only. Two more
    // trailing f32s: the struct's 16-byte alignment still rounds the size to the
    // 512 it already occupied, so no offset above moves. Mirror gradientOpacity
    // and silhouettePower in gl/renderShader.ts. The depth-pick shader shares
    // this struct but never reads them -- a pick reads geometry, not opacity.
    gradientOpacity: f32,
    silhouettePower: f32,
    // 1.0 applies the background's step-size opacity correction to the overlay
    // pass. The last trailing lane before 512, so nothing moves. Mirrors
    // overlayOpacityCorrection in gl/renderShader.ts.
    overlayOpacityCorrection: f32,
}

// Volume render modes, mirroring VOLUME_RENDER_MODE in NVConstants.ts.
// renderMode is an f32, so always compare by proximity: a \`> 0.5\` test reads
// SLICES as MAXIMUM.
const RENDER_MODE_MAXIMUM: f32 = ${P.RENDER_MODE_MAXIMUM}.0;
const RENDER_MODE_SLICES: f32 = ${P.RENDER_MODE_SLICES}.0;

fn isRenderMode(mode: f32) -> bool {
    return abs(params.renderMode - mode) < 0.5;
}

// The three crosshair planes, in full-volume texture fraction, for
// RENDER_MODE_SLICES. They ride in three of the vec4 trailing lanes above so
// the 512-byte Params struct (256-byte aligned, one slot per tile AND per
// chunk) does not grow. Written by _writeRenderParams in wgpu/render.ts; 1.0
// when unused, which is off-cube and hits nothing.
fn sliceFrac() -> vec3f {
    return vec3f(params.chunkSubOrigin.w, params.chunkSubSize.w, params.dataOriginTexFrac.w);
}

// volumeIsAlphaClipDark, in dataSizeTexFrac's trailing lane. A voxel the
// colormap made fully transparent is dropped rather than painted, which is what
// lets the planes behind a SLICES plane show through. The 2D tiles take the
// same flag as a plain uniform; the ray-march never needed it, because it
// samples that alpha directly.
fn alphaClipDark() -> bool {
    return params.dataSizeTexFrac.w > 0.5;
}

${Cn}
// Remap a sample position from full-volume [0,1] cube space to the local chunk
// texture's [dataOrigin, dataOrigin+dataSize] region (preserves trilinear halo
// access at chunk seams). Identity for non-chunked volumes.
fn chunkTexCoord(samplePos: vec3f) -> vec3f {
    let chunkLocal = (samplePos - params.chunkSubOrigin.xyz) / params.chunkSubSize.xyz;
    return params.dataOriginTexFrac.xyz + chunkLocal * params.dataSizeTexFrac.xyz;
}
${wn}

// Tricubic B-spline reconstruction in 8 hardware-trilinear fetches
// (Sigg & Hadwiger, GPU Gems 2 ch. 20; Ruijters & Thevenaz formulation). The
// 4x4x4 kernel has non-negative weights only, so each opposed pair of taps
// collapses into one linear fetch at a weighted offset. Approximating, not
// interpolating: it smooths by design, which is the point here. Requires a
// LINEAR-filtered sampler, which tex_sampler is.
//
// Support reaches 2 texels either side of the sample, so a CHUNKED volume needs
// a brick halo of at least 2 or brick faces read past their owned data and seam.
// See VolumeRenderConfig.isCubicInterpolation. Mirrors sampleTricubic in
// gl/renderShader.ts -- keep the two in step.
//
// coord is already in THIS texture's [0,1] space (post chunkTexCoord).
fn sampleTricubic(tex: texture_3d<f32>, samp: sampler, coord: vec3f) -> vec4f {
    let dims = vec3f(textureDimensions(tex, 0));
    let grid = coord * dims - 0.5;
    let idx = floor(grid);
    let f = grid - idx;
    let g = vec3f(1.0) - f;
    let w0 = (1.0 / 6.0) * g * g * g;
    let w1 = vec3f(2.0 / 3.0) - 0.5 * f * f * (vec3f(2.0) - f);
    let w2 = vec3f(2.0 / 3.0) - 0.5 * g * g * (vec3f(2.0) - g);
    let w3 = (1.0 / 6.0) * f * f * f;
    let s0 = w0 + w1;
    let s1 = w2 + w3;
    let inv = vec3f(1.0) / dims;
    let h0 = inv * ((w1 / s0) - 0.5 + idx);
    let h1 = inv * ((w3 / s1) + 1.5 + idx);
    var c000 = textureSampleLevel(tex, samp, vec3f(h0.x, h0.y, h0.z), 0.0);
    let c100 = textureSampleLevel(tex, samp, vec3f(h1.x, h0.y, h0.z), 0.0);
    c000 = mix(c100, c000, s0.x);
    var c010 = textureSampleLevel(tex, samp, vec3f(h0.x, h1.y, h0.z), 0.0);
    let c110 = textureSampleLevel(tex, samp, vec3f(h1.x, h1.y, h0.z), 0.0);
    c010 = mix(c110, c010, s0.x);
    c000 = mix(c010, c000, s0.y);
    var c001 = textureSampleLevel(tex, samp, vec3f(h0.x, h0.y, h1.z), 0.0);
    let c101 = textureSampleLevel(tex, samp, vec3f(h1.x, h0.y, h1.z), 0.0);
    c001 = mix(c101, c001, s0.x);
    var c011 = textureSampleLevel(tex, samp, vec3f(h0.x, h1.y, h1.z), 0.0);
    let c111 = textureSampleLevel(tex, samp, vec3f(h1.x, h1.y, h1.z), 0.0);
    c011 = mix(c111, c011, s0.x);
    c001 = mix(c011, c001, s0.y);
    return mix(c001, c000, s0.z);
}

fn rayAxisRange(start: f32, dir: f32, boxMin: f32, boxMax: f32) -> vec2f {
    if (abs(dir) < 1e-8) {
        if (start < boxMin || start > boxMax) {
            return vec2f(1e20, -1e20);
        }
        return vec2f(-1e20, 1e20);
    }
    let t0 = (boxMin - start) / dir;
    let t1 = (boxMax - start) / dir;
    return vec2f(min(t0, t1), max(t0, t1));
}

fn rayBoxRange(startObj: vec3f, dir: vec3f, boxMin: vec3f, boxMax: vec3f) -> vec2f {
    let rx = rayAxisRange(startObj.x, dir.x, boxMin.x, boxMax.x);
    let ry = rayAxisRange(startObj.y, dir.y, boxMin.y, boxMax.y);
    let rz = rayAxisRange(startObj.z, dir.z, boxMin.z, boxMax.z);
    return vec2f(max(rx.x, max(ry.x, rz.x)), min(rx.y, min(ry.y, rz.y)));
}

fn chunkDrawOrigin() -> vec3f {
    let dataSize = max(params.dataSizeTexFrac.xyz, vec3f(1e-8));
    return params.chunkSubOrigin.xyz - params.chunkSubSize.xyz * (params.dataOriginTexFrac.xyz / dataSize);
}

fn chunkDrawSize() -> vec3f {
    let dataSize = max(params.dataSizeTexFrac.xyz, vec3f(1e-8));
    return params.chunkSubSize.xyz / dataSize;
}

struct VertexInput {
    @location(0) position: vec3f,
};

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) vColor: vec3f,
};

struct FragmentOutput {
    @location(0) color: vec4<f32>,
    @builtin(frag_depth) fragDepth: f32,
};

@group(0) @binding(0)
var<uniform> params: Params;

@group(0) @binding(1)
var volume: texture_3d<f32>;

@group(0) @binding(2)
var matcap: texture_2d<f32>;

@group(0) @binding(3)
var tex_sampler: sampler;

@group(0) @binding(4)
var volumeGradient: texture_3d<f32>;

@group(0) @binding(5)
var overlay: texture_3d<f32>;

@group(0) @binding(6)
var paqd: texture_3d<f32>;

@group(0) @binding(7)
var drawing: texture_3d<f32>;

@group(0) @binding(8)
var nearest_sampler: sampler;

@group(0) @binding(9)
var paqdLut: texture_2d<f32>;

@vertex
fn vertex_main(vert: VertexInput) -> VertexOutput {
    var out: VertexOutput;
    // Place this draw's cube into the chunk texture footprint in the full
    // volume's [0,1] cube. For non-chunked draws, drawOrigin=0 and drawSize=1.
    let subPos = chunkDrawOrigin() + vert.position * chunkDrawSize();
    let texVox = params.volumeTexDimsFull.xyz;
    let voxelSpacePos = (subPos * texVox) - 0.5;
    let vPos = (vec4<f32>(voxelSpacePos, 1.0) * params.matRAS).xyz;
    var gl_pos = vec4<f32>(params.mvpMtx * vec4<f32>(vPos, 1.0));
    out.position = gl_pos;
    out.vColor = subPos;
    return out;
}

// Clip-space position of a point given in full-volume texture fraction. Same
// chain the vertex shader runs, so a fragment can recover where its sample
// landed on screen without a varying.
fn frac2clip(frac: vec3f) -> vec4f {
    var pos: vec4f = vec4f(frac, 1.0);
    let dim: vec4f = vec4f(params.volumeTexDimsFull.xyz, 1.0);
    pos = pos * dim;
    let shim: vec4f = vec4f(-0.5, -0.5, -0.5, 0.0);
    pos += shim;
    // WGSL matrices are column-major.
    // In GLSL 'transpose(matRAS) * pos' is equivalent to 'pos * matRAS' in WGSL
    let mm: vec4f = pos * params.matRAS;
    return params.mvpMtx * vec4f(mm.xyz, 1.0);
}

fn frac2ndc(frac: vec3f) -> f32 {
    let gl_pos: vec4f = frac2clip(frac);
    let z_ndc: f32 = gl_pos.z / gl_pos.w;
    // orthoZO produces clip Z in [0,1], matching WebGPU's native NDC range
    return z_ndc;
}

fn GetBackPosition(startTex: vec3f) -> vec3f {
    let volScale = params.volScale.xyz;
    let rayDir = params.rayDir.xyz;
    // Clip ray to the chunk's sub-cube in object space, not the full cube.
    // For non-chunked: subMin=0, subMax=volScale (identical to original).
    let subMin = params.chunkSubOrigin.xyz * volScale;
    let subMax = (params.chunkSubOrigin.xyz + params.chunkSubSize.xyz) * volScale;
    let startObj = startTex * volScale;
    let range = rayBoxRange(startObj, rayDir, subMin, subMax);
    let t = max(range.y, max(range.x, 0.0));
    return (startObj + (rayDir * t)) / volScale;
}

fn GetFrontPosition(startTex: vec3f) -> vec3f {
    let volScale = params.volScale.xyz;
    let rayDir = params.rayDir.xyz;
    let subMin = params.chunkSubOrigin.xyz * volScale;
    let subMax = (params.chunkSubOrigin.xyz + params.chunkSubSize.xyz) * volScale;
    let startObj = startTex * volScale;
    let t = max(rayBoxRange(startObj, rayDir, subMin, subMax).x, 0.0);
    return (startObj + (rayDir * t)) / volScale;
}

fn GetFullFrontPosition(startTex: vec3f) -> vec3f {
    let volScale = params.volScale.xyz;
    let rayDir = params.rayDir.xyz;
    let startObj = startTex * volScale;
    let t = rayBoxRange(startObj, -rayDir, vec3f(0.0), volScale).y;
    return (startObj - (rayDir * t)) / volScale;
}

fn raySamplePhase(startTex: vec3f, stepSize: f32) -> f32 {
    let fullFront = GetFullFrontPosition(startTex);
    let traveled = length(startTex - fullFront);
    let grid = traveled / max(stepSize, 1e-8);
    // Continue the full-volume centered sample lattice through each chunk.
    // If a global sample lands exactly on a chunk boundary, use the next
    // sample in the nearer chunk so the boundary is not double-counted.
    var phase = floor(grid + 0.5) + 0.5 - grid;
    if (phase <= 0.001) {
        phase += 1.0;
    }
    return clamp(phase, 0.001, 1.0);
}

// Re-anchor a position handed over by the coarse (fast) pass onto the fine
// sample lattice. The fast pass strides 1.9 voxels, which is not a whole number
// of fine steps, so resuming the fine march exactly where the fast pass stopped
// leaves the fine lattice with a phase set by how many fast steps were taken --
// floor(depth / 1.9), a sawtooth in depth-to-first-hit. Snapping back to the
// ray's own phase makes the fine samples land in the same places regardless of
// where the fast pass stopped, so a chunk's samples do not shift when a
// neighbouring chunk changes where empty-space skipping ends.
fn snapToSampleLattice(dist: f32, phase: f32, stepSize: f32) -> f32 {
    let n = floor(dist / max(stepSize, 1e-8) - phase);
    return (phase + max(n, 0.0)) * stepSize;
}

// see if clip plane trims ray sampling range sampleStartEnd.x..y
fn clipSampleRange(dir: vec3f, rayStart: vec4f, clipPlane: vec4f, sampleStartEnd: ptr<function, vec2f>, hasClip: ptr<function, bool>) {
    let CSR_EPS = 1e-6;
    // quick exit: no clip plane
    if (clipPlane.a > 1.0 || clipPlane.a < -1.0) {
        return;
    }
    let depth = - clipPlane.a;
    *hasClip = true;
    // quick exit: empty range
    if (((*sampleStartEnd).y - (*sampleStartEnd).x) <= CSR_EPS) {
        return;
    }
    // Which side does the ray start on? (plane eqn: dot(n, p-0.5) + a = 0)
    let sampleSide = dot(clipPlane.xyz, rayStart.xyz - 0.5) + depth;
    let startsFront = (sampleSide < 0.0);
    var dis = -1.0;
    // plane normal dot ray direction
    let cdot = dot(dir, clipPlane.xyz);
    // avoid division by 0 for near-parallel plane
    if (abs(cdot) >= CSR_EPS) {
        dis = (-depth - dot(clipPlane.xyz, rayStart.xyz - 0.5)) / cdot;
    }
    if (dis < 0.0 || dis > (*sampleStartEnd).y + CSR_EPS) {
        if (startsFront) {
            *sampleStartEnd = vec2f(0.0, 0.0);
        }
        return;
    }
    let frontface = (cdot > 0.0);
    if (frontface) {
        (*sampleStartEnd).x = max((*sampleStartEnd).x, dis);
    } else {
        (*sampleStartEnd).y = min((*sampleStartEnd).y, dis);
    }
    // if nothing remains, mark empty
    if ((*sampleStartEnd).y - (*sampleStartEnd).x <= CSR_EPS) {
        *sampleStartEnd = vec2f(0.0, 0.0);
    }
}
`,En=`
fn packDepth(d_in: f32) -> vec4f {
  let d = clamp(d_in, 0.0, 1.0);
  var enc = fract(vec3f(1.0, 255.0, 65025.0) * d);
  enc -= enc.yzz * vec3f(1.0 / 255.0, 1.0 / 255.0, 0.0);
  return vec4f(enc, 1.0);
}
`,Dn=`${En}

// The layers sampleSlice (wgpu/render.wgsl) composites on a plane over the
// base and the overlay: a PAQD label with a non-zero eased alpha, or a painted
// drawing voxel, is drawn even where both of those are transparent, so it has
// to be pickable there too. Same nearest texel, same thresholds as the render.
// A missing layer is the placeholder texture, which the size guard skips.
// Mirrored in gl/depthPickShader.ts and, for chunked volumes the GPU pick
// cannot sample, in view/planeVisibility.ts.
fn planeLayerVisible(volCoord: vec3f) -> bool {
  if (textureDimensions(paqd, 0).x > 2) {
    let pDims = vec3f(textureDimensions(paqd, 0));
    let raw = textureLoad(paqd, vec3i(clamp(volCoord * pDims, vec3f(0.0), pDims - 1.0)), 0);
    if (raw.b + raw.a > 0.004 && paqdEaseAlpha(raw.b, params.paqdUniforms) > 0.0) { return true; }
  }
  if (textureDimensions(drawing, 0).x > 2) {
    let dDims = vec3f(textureDimensions(drawing, 0));
    let dc = textureLoad(drawing, vec3i(clamp(volCoord * dDims, vec3f(0.0), dDims - 1.0)), 0);
    if (dc.a > 0.0) { return true; }
  }
  return false;
}

@fragment
fn fragment_main(in: VertexOutput) -> FragmentOutput {
  let rayStart = in.vColor;
  var start = GetFrontPosition(rayStart);
  let backPosition = GetBackPosition(rayStart);
  let dirVec = backPosition - start;
  var len = length(dirVec);
  if (!(len > 0.0) || len > 3.0) {
    discard;
    var dummy: FragmentOutput;
    return dummy;
  }
  let dir = dirVec / len;
  let texVox = params.volumeTexDimsFull.xyz;
  let lenVox = length(dirVec * texVox);
  if (lenVox < 0.5) {
    discard;
    var dummy: FragmentOutput;
    return dummy;
  }
  // SLICES mode draws three planes, not a marched surface, so the pick lands on
  // the nearest VISIBLE plane hit. Visibility must be the same rule the render
  // uses (background baked alpha, the overlay, a PAQD label or the drawing), or
  // a double-click lands somewhere the user cannot see. Mirrored in
  // gl/depthPickShader.ts.
  if (isRenderMode(RENDER_MODE_SLICES)) {
    let planes = sliceFrac();
    var best = -1.0;
    for (var k: i32 = 0; k < 3; k++) {
      if (abs(dir[k]) < 1e-8) { continue; }
      let tk = (planes[k] - start[k]) / dir[k];
      if (tk < 0.0 || tk >= len) { continue; }
      if (best >= 0.0 && tk >= best) { continue; }
      let pos = start + dir * tk;
      // The same visibility rule sampleSlice draws with: without alpha clipping
      // the whole plane is a solid slab, so every in-cube hit is pickable.
      var visible = !alphaClipDark();
      // backOpacity 0: a channel stack, whose drawn channels are all in the overlay.
      if (!visible && params.backOpacity > 0.0) { visible = textureSampleLevel(volume, tex_sampler, chunkTexCoord(pos), 0.0).a > 0.0; }
      if (!visible && params.numVolumes > 1.0) {
        visible = textureSampleLevel(overlay, tex_sampler, chunkTexCoord(pos), 0.0).a > 0.0;
      }
      if (!visible) { visible = planeLayerVisible(chunkTexCoord(pos)); }
      if (visible) { best = tk; }
    }
    if (best < 0.0) {
      discard;
      var dummy: FragmentOutput;
      return dummy;
    }
    let sliceDepth = frac2ndc(start + dir * best);
    var sliceOut: FragmentOutput;
    sliceOut.color = packDepth((sliceDepth + 1.0) / 2.0);
    sliceOut.fragDepth = sliceDepth;
    return sliceOut;
  }
  // Save original ray for overlay passes (overlay ignores clip planes)
  let origStart = start;
  let origLen = len;
  let stepSize = len / lenVox;
  let deltaDir = vec4f(dir * stepSize, stepSize);
  var sampleRange = vec2f(0.0, len);
  let cutaway = params.isClipCutaway > 0.5;
  var hasClip = false;
  for (var i: i32 = 0; i < MAX_CLIP_PLANES; i++) {
    clipSampleRange(dir, vec4f(start, 0.0), params.clipPlanes[i], &sampleRange, &hasClip);
  }
  let isClip = (sampleRange.x > 0.0) || ((sampleRange.y < len) && (sampleRange.y > 0.0));
  // Check if clip plane configuration eliminates background entirely; a
  // channel stack (backOpacity 0) picks from the overlay, which holds every
  // drawn channel, so a hidden volumes[0] cannot answer. Mirrored in
  // gl/depthPickShader.ts.
  var skipBackground = params.backOpacity <= 0.0;
  if (cutaway) {
    if (hasClip && sampleRange.x <= 0.0 && sampleRange.y >= len) {
      skipBackground = true;
    }
  } else {
    if (sampleRange.x >= sampleRange.y) {
      skipBackground = true;
    }
  }
  // Match the visual renderer's full-volume ray-sample phase.
  let origRan = raySamplePhase(origStart, stepSize);
  var ran = origRan;
  let stepSizeFast = stepSize * 1.9;
  let deltaDirFast = vec4f(dir * stepSizeFast, stepSizeFast);
  // --- Background depth pick ---
  var bgDepth = 1.0;  // far sentinel
  var bgHit = false;
  if (!skipBackground) {
    if (!cutaway && isClip) {
      start += dir * sampleRange.x;
      len = sampleRange.y - sampleRange.x;
    }
    ran = raySamplePhase(start, stepSize);
    var samplePos = vec4f(start + dir * (stepSize * ran), stepSize * ran);
    let samplePosStart = samplePos;
    // Fast pass
    for (var j: i32 = 0; j < 1024; j++) {
      if (samplePos.a > len) { break; }
      if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
        samplePos += deltaDirFast;
        continue;
      }
      let alpha = textureSampleLevel(volume, tex_sampler, chunkTexCoord(samplePos.xyz), 0.0).a;
      if (alpha >= 0.01) { break; }
      samplePos += deltaDirFast;
    }
    if (samplePos.a >= len) {
      // Fast pass found nothing — use clip plane depth as fallback
      if (!cutaway && isClip) {
        bgDepth = frac2ndc(start);
        bgHit = true;
      }
    } else {
      // Retract and fine pass
      samplePos -= deltaDirFast;
      if (samplePos.a < 0.0) { samplePos = samplePosStart; }
      for (var fi: i32 = 0; fi < 2048; fi++) {
        if (samplePos.a > len) { break; }
        if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
          samplePos += deltaDir;
          continue;
        }
        let alpha = textureSampleLevel(volume, tex_sampler, chunkTexCoord(samplePos.xyz), 0.0).a;
        if (alpha >= 0.01) {
          bgDepth = frac2ndc(samplePos.xyz);
          bgHit = true;
          break;
        }
        samplePos += deltaDir;
      }
      // If fine pass found nothing, use clip plane as fallback
      if (!bgHit && !cutaway && isClip) {
        bgDepth = frac2ndc(start);
        bgHit = true;
      }
    }
  }
  // --- Overlay depth pick. Overlays ignore the clip plane by default, but
  // when clipPlaneOverlay is set the RENDER clips them with the base (solid
  // keeps [sampleRange.x, sampleRange.y], cutaway skips it; see render.wgsl
  // clipPassSkip). The pick must march the same clipped ray, or a
  // double-click lands on invisible cut-away voxels in front of the plane.
  // Gate on hasClip, matching the render. ---
  var overDepth = 1.0;
  var overHit = false;
  let clipOverlay = (params.clipPlaneOverlay > 0.5) && hasClip;
  if (params.numVolumes > 1.0) {
    var overSamplePos = vec4f(origStart + dir * (stepSize * origRan), stepSize * origRan);
    let overSamplePosStart = overSamplePos;
    // Overlay fast pass
    for (var oj: i32 = 0; oj < 1024; oj++) {
      if (overSamplePos.a > origLen) { break; }
      if (clipOverlay && !cutaway && overSamplePos.a > sampleRange.y) { break; }
      let ovInRangeFast = overSamplePos.a >= sampleRange.x && overSamplePos.a <= sampleRange.y;
      if (clipOverlay && select(!ovInRangeFast, ovInRangeFast, cutaway)) {
        overSamplePos += deltaDirFast;
        continue;
      }
      let alpha = textureSampleLevel(overlay, tex_sampler, overSamplePos.xyz, 0.0).a;
      if (alpha >= 0.01) { break; }
      overSamplePos += deltaDirFast;
    }
    if (overSamplePos.a < origLen) {
      overSamplePos -= deltaDirFast;
      if (overSamplePos.a < 0.0) { overSamplePos = overSamplePosStart; }
      // Overlay fine pass
      for (var oi: i32 = 0; oi < 2048; oi++) {
        if (overSamplePos.a > origLen) { break; }
        if (clipOverlay && !cutaway && overSamplePos.a > sampleRange.y) { break; }
        let ovInRange = overSamplePos.a >= sampleRange.x && overSamplePos.a <= sampleRange.y;
        if (clipOverlay && select(!ovInRange, ovInRange, cutaway)) {
          overSamplePos += deltaDir;
          continue;
        }
        let alpha = textureSampleLevel(overlay, tex_sampler, overSamplePos.xyz, 0.0).a;
        if (alpha >= 0.01) {
          overDepth = frac2ndc(overSamplePos.xyz);
          overHit = true;
          break;
        }
        overSamplePos += deltaDir;
      }
    }
  }
  // Output nearest depth from background or overlay
  if (!bgHit && !overHit) {
    discard;
    var dummy: FragmentOutput;
    return dummy;
  }
  var finalDepth = 1.0;
  if (bgHit && overHit) {
    finalDepth = min(bgDepth, overDepth);
  } else if (bgHit) {
    finalDepth = bgDepth;
  } else {
    finalDepth = overDepth;
  }
  var output: FragmentOutput;
  output.color = packDepth((finalDepth + 1.0) / 2.0);
  output.fragDepth = finalDepth;
  return output;
}
`,On=`
struct Params {
  mvpMtx: mat4x4f,
  normMtx: mat4x4f,
  clipPlane: vec4f,
  opacity: f32,
  _pad1: f32,
  _pad2: f32,
  _pad3: f32,
  crosscutMM: vec4f,
  ccPlanes: mat4x4f,
};

@group(0) @binding(0) var<uniform> params: Params;

struct VertexInput {
  @location(0) position: vec3f,
  @location(1) normal: vec3f,
  @location(2) color: vec4f,
};

struct VertexOutput {
  @builtin(position) position: vec4f,
};

@vertex
fn vertex_main(vert: VertexInput) -> VertexOutput {
  var out: VertexOutput;
  out.position = params.mvpMtx * vec4f(vert.position, 1.0);
  return out;
}
${En}
@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
  // gl_FragCoord.z is in [0,1] for WebGPU. Map to [0.5,1.0] for unprojectScreen.
  let packed = packDepth((in.position.z + 1.0) / 2.0);
  // alpha=0.5 signals "mesh" hit (volume uses alpha=1.0)
  return vec4f(packed.xyz, 0.5);
}
`,K=/* @__PURE__ */ new WeakMap;function kn(e,t,n,r,i){let a=e.createShaderModule({code:n});return e.createRenderPipeline({layout:e.createPipelineLayout({bindGroupLayouts:[t]}),vertex:{module:a,entryPoint:`vertex_main`,buffers:[r]},fragment:{module:a,entryPoint:`fragment_main`,targets:[{format:`rgba8unorm`}]},depthStencil:{depthWriteEnabled:!0,depthCompare:`less`,format:`depth24plus`},primitive:i})}function An(e,t,n){let r=e.createTexture({size:[1,1],format:`rgba8unorm`,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC}),i=e.createTexture({size:[1,1],format:`depth24plus`,usage:GPUTextureUsage.RENDER_ATTACHMENT}),a=e.createBuffer({size:256,usage:GPUBufferUsage.COPY_DST|GPUBufferUsage.MAP_READ}),o=t?kn(e,t,Tn+Dn,{arrayStride:12,attributes:[{format:`float32x3`,offset:0,shaderLocation:0}]},{topology:`triangle-strip`,stripIndexFormat:`uint16`,cullMode:`back`}):null,s=n?kn(e,n,On,at,{topology:`triangle-list`,cullMode:`back`}):null;K.set(e,{colorTexture:r,depthTexture:i,readbackBuffer:a,volumePipeline:o,meshPipeline:s})}async function jn(e){let{device:t}=e,n=K.get(t);if(!n)return null;let{colorTexture:r,depthTexture:i,readbackBuffer:a,volumePipeline:o,meshPipeline:s}=n,c=t.createCommandEncoder(),l=c.beginRenderPass({colorAttachments:[{view:r.createView(),loadOp:`clear`,clearValue:{r:0,g:0,b:0,a:0},storeOp:`store`}],depthStencilAttachment:{view:i.createView(),depthClearValue:1,depthLoadOp:`clear`,depthStoreOp:`store`}});if(l.setViewport(0,0,1,1,0,1),o&&e.volumeBindGroup&&e.volumeVertexBuffer&&e.volumeIndexBuffer&&e.volumeParamsBuffer&&e.volumeUniformData&&(t.queue.writeBuffer(e.volumeParamsBuffer,0,e.volumeUniformData),l.setPipeline(o),l.setBindGroup(0,e.volumeBindGroup,[0]),l.setVertexBuffer(0,e.volumeVertexBuffer),l.setIndexBuffer(e.volumeIndexBuffer,`uint16`),l.drawIndexed(e.volumeIndexCount)),s)for(let n of e.meshes)n.bindGroup&&n.vertexBuffer&&n.indexBuffer&&n.uniformBuffer&&(t.queue.writeBuffer(n.uniformBuffer,0,n.uniformData),l.setPipeline(s),l.setBindGroup(0,n.bindGroup,[0]),l.setVertexBuffer(0,n.vertexBuffer),l.setIndexBuffer(n.indexBuffer,`uint32`),l.drawIndexed(n.indexCount));l.end(),c.copyTextureToBuffer({texture:r},{buffer:a,bytesPerRow:256},[1,1]),t.queue.submit([c.finish()]);try{await a.mapAsync(GPUMapMode.READ)}catch(e){if(K.get(t)!==n)return null;throw e}let u=new Uint8Array(a.getMappedRange(0,4)),d=u[0],f=u[1],p=u[2],m=u[3];if(a.unmap(),m===0)return h.debug(`depthPick: miss (alpha=0)`),null;let g=d/255+f/65025+p/16581375,_=m<200;return h.debug(`depthPick: pixel=[${d},${f},${p},${m}] depth=${g} isMesh=${_}`),{depth:g,isMesh:_}}function Mn(e,t,n,r,i){let a=e*2-1,o=1-t*2,s=Ee();it(s,s,[-a,-o,0]);let c=Ee();Qe(c,c,[n,r,1]),pe(s,c,s);let l=Ee();return pe(l,s,i),l}function Nn(e){let t=K.get(e);t&&(t.colorTexture.destroy(),t.depthTexture.destroy(),t.readbackBuffer.destroy(),K.delete(e))}var Pn=class extends v{constructor(...e){super(...e),this._panels=new ut,this._glyphs=new lt,this._atlas=null,this._ownsAtlas=!1,this._format=`bgra8unorm`,this._msaaCount=1}async init(e,t,n,r,i=`depth24plus`){let a=await this.loadFontAtlas(r,async e=>createImageBitmap(await Fe(e)),e=>e.close());a&&(this._atlas=a.atlas,this._ownsAtlas=!a.isShared,this._format=t,this._msaaCount=n,this._depthFormat=i??void 0,this.isReady=!0)}resize(e,t,n,r=1,i=.4,a=13){this.isReady&&this.resizeFont(t,n,r,i,a)}draw(e,t,n){if(!this.isReady||!this._atlas||n.length===0)return;let r=this._format,i=this._msaaCount,a=this._depthFormat,o=this._width,s=this._height;this._panels.draw(e,t,r,i,a,ye(n),o,s);let{glyphs:c,count:l}=this.packGlyphs(n);this._glyphs.draw(e,t,r,i,a,this._atlas,c,l,o,s)}destroy(){this._panels.destroy(),this._glyphs.destroy(),this._ownsAtlas&&this._atlas?.close(),this._atlas=null,this.resetFontState()}},Fn=`struct PolygonUniforms {
  canvasSize: vec2f,
};

@group(0) @binding(0) var<uniform> u: PolygonUniforms;

struct VertexInput {
  @location(0) position: vec2f,
  @location(1) color: vec4f,
};

struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) color: vec4f,
};

@vertex
fn vertex_main(in: VertexInput) -> VertexOutput {
  let ndc = (in.position / u.canvasSize) * 2.0 - 1.0;
  var out: VertexOutput;
  out.position = vec4f(ndc.x, -ndc.y, 0.0, 1.0);
  out.color = in.color;
  return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
  return in.color;
}
`,In=class extends T{constructor(...e){super(...e),this._pipeline=null,this._uniformBuffer=null,this._bindGroupLayout=null,this._bindGroup=null,this._vertexBuf=new U(`vertex`,6144),this._indexBuf=new U(`index`,2048)}async init(e,t,n){this.isReady||=(this._uniformBuffer=B(e,16),this._bindGroupLayout=jt(e,GPUShaderStage.VERTEX),this._bindGroup=Mt(e,this._bindGroupLayout,this._uniformBuffer),this._pipeline=e.createRenderPipeline(H(e,{module:e.createShaderModule({code:Fn}),bindGroupLayouts:[this._bindGroupLayout],format:t,msaaCount:n,depthStencil:z(),primitive:{topology:`triangle-list`},buffers:[{arrayStride:24,attributes:[{shaderLocation:0,offset:0,format:`float32x2`},{shaderLocation:1,offset:8,format:`float32x4`}]}]})),!0)}resize(e,t,n){this.isReady&&this._uniformBuffer&&e.queue.writeBuffer(this._uniformBuffer,0,new Float32Array([t,n,0,0]))}draw(e,t,n){if(!this.isReady||!this._pipeline||!this._bindGroup||n.fillVertices.length===0||n.fillIndices.length===0)return;let r=this._vertexBuf.write(e,n.fillVertices),i=this._indexBuf.write(e,n.fillIndices);t.setPipeline(this._pipeline),t.setBindGroup(0,this._bindGroup),t.setVertexBuffer(0,r),t.setIndexBuffer(i,`uint32`),t.drawIndexed(n.fillIndices.length)}destroy(){this._vertexBuf.destroy(),this._indexBuf.destroy(),this._uniformBuffer?.destroy(),this._uniformBuffer=null,this._pipeline=null,this._bindGroupLayout=null,this._bindGroup=null,this.isReady=!1}},Ln=`struct Uniforms {
  mvpMatrix: mat4x4f,
  opacityMultiplier: f32,
};

@group(0) @binding(0) var<uniform> u: Uniforms;

struct VertexInput {
  @location(0) position: vec3f,
  @location(1) color: vec4f,
};

struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) color: vec4f,
};

@vertex
fn vertex_main(in: VertexInput) -> VertexOutput {
  var out: VertexOutput;
  out.position = u.mvpMatrix * vec4f(in.position, 1.0);
  out.color = vec4f(in.color.rgb, in.color.a * u.opacityMultiplier);
  return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
  return in.color;
}
`,Rn=80,zn=2,Bn=class extends T{constructor(...e){super(...e),this._pipeline=null,this._xrayPipeline=null,this._uniformBuffer=null,this._xrayUniformBuffer=null,this._bindGroupLayout=null,this._bindGroup=null,this._xrayBindGroup=null,this._vertexBuf=new U(`vertex`,7168,zn),this._indexBuf=new U(`index`,2048,zn),this._uniformData=new Float32Array(Rn/4)}async init(e,t,n){if(this.isReady)return;this._uniformBuffer=B(e,Rn),this._xrayUniformBuffer=B(e,Rn),this._bindGroupLayout=jt(e,GPUShaderStage.VERTEX),this._bindGroup=Mt(e,this._bindGroupLayout,this._uniformBuffer),this._xrayBindGroup=Mt(e,this._bindGroupLayout,this._xrayUniformBuffer);let r=H(e,{module:e.createShaderModule({code:Ln}),bindGroupLayouts:[this._bindGroupLayout],format:t,msaaCount:n,primitive:{topology:`triangle-list`,cullMode:`none`},buffers:[{arrayStride:28,attributes:[{shaderLocation:0,offset:0,format:`float32x3`},{shaderLocation:1,offset:12,format:`float32x4`}]}]}),i=e=>({depthWriteEnabled:!1,depthCompare:e,format:`depth24plus`});this._pipeline=e.createRenderPipeline({...r,depthStencil:i(`less`)}),this._xrayPipeline=e.createRenderPipeline({...r,depthStencil:i(`greater`)}),this.isReady=!0}_uploadBuffers(e,t){this._vertexBuf.write(e,t.vertices),this._indexBuf.write(e,t.indices)}_writeUniform(e,t,n,r){this._uniformData.set(n,0),this._uniformData[16]=r,e.queue.writeBuffer(t,0,this._uniformData)}draw(e,t,n,r){this.isReady&&this._pipeline&&this._bindGroup&&this._uniformBuffer&&n.vertices.length!==0&&n.indices.length!==0&&(this._uploadBuffers(e,n),this._writeUniform(e,this._uniformBuffer,r,1),t.setPipeline(this._pipeline),t.setBindGroup(0,this._bindGroup),t.setVertexBuffer(0,this._vertexBuf.buffer),t.setIndexBuffer(this._indexBuf.buffer,`uint32`),t.drawIndexed(n.indices.length))}drawXRay(e,t,n,r,i){this.isReady&&this._xrayPipeline&&this._xrayBindGroup&&this._xrayUniformBuffer&&n.vertices.length!==0&&n.indices.length!==0&&(this._writeUniform(e,this._xrayUniformBuffer,r,i),t.setPipeline(this._xrayPipeline),t.setBindGroup(0,this._xrayBindGroup),t.setVertexBuffer(0,this._vertexBuf.buffer),t.setIndexBuffer(this._indexBuf.buffer,`uint32`),t.drawIndexed(n.indices.length))}destroy(){this._vertexBuf.destroy(),this._indexBuf.destroy(),this._uniformBuffer?.destroy(),this._xrayUniformBuffer?.destroy(),this._uniformBuffer=null,this._xrayUniformBuffer=null,this._pipeline=null,this._xrayPipeline=null,this._bindGroupLayout=null,this._bindGroup=null,this._xrayBindGroup=null,this.isReady=!1}},Vn=`// Unified orient compute shader: transforms a scalar volume to RGBA8 via matrix,
// calibration, and colormap lookup. Handles both base volumes and overlays.
// Matches the WebGL2 orientOverlay fragment shader for identical results.

struct Uniforms {
  mtxRow0   : vec4<f32>,  // transformation matrix row 0 (output → input texture coords)
  mtxRow1   : vec4<f32>,  // transformation matrix row 1
  mtxRow2   : vec4<f32>,  // transformation matrix row 2
  mtxRow3   : vec4<f32>,  // transformation matrix row 3
  params    : vec4<f32>,  // slope, intercept, cal_min, cal_max
  negParams : vec4<f32>,  // cal_minNeg, cal_maxNeg, isAlphaThreshold, isColorbarFromZero
  flags     : vec4<f32>,  // overlayOpacity, isLabel, labelMin, labelWidth
  modMtxRow0 : vec4<f32>, // modulation matrix row 0 (output → modulator texture coords)
  modMtxRow1 : vec4<f32>, // modulation matrix row 1
  modMtxRow2 : vec4<f32>, // modulation matrix row 2
  modMtxRow3 : vec4<f32>, // modulation matrix row 3
  modFlags  : vec4<f32>,  // x = modulation mode (0 none, 1 RGB, 2 alpha), y = atlasOutline, z = keep colormap alpha
};

@group(0) @binding(0) var<uniform> u : Uniforms;

// The host replaces "texture_3d<u32>" with "texture_3d<f32>" or "texture_3d<i32>"
@group(0) @binding(1) var scalarTex : texture_3d<u32>;
@group(0) @binding(2) var colorMap  : texture_2d<f32>;
@group(0) @binding(3) var rgbaOut   : texture_storage_3d<rgba8unorm, write>;
@group(0) @binding(4) var samp      : sampler;
@group(0) @binding(5) var colorMapNeg : texture_2d<f32>;
// Modulation weight (always f32, [0,1], modulator native order); textureLoad (no sampler).
@group(0) @binding(6) var modTex : texture_3d<f32>;

@compute @workgroup_size(8, 8, 4)
fn main(@builtin(global_invocation_id) gid : vec3<u32>) {
  let outX = i32(gid.x);
  let outY = i32(gid.y);
  let outZ = i32(gid.z);

  let dimsOut = textureDimensions(rgbaOut);
  if (outX >= i32(dimsOut.x) || outY >= i32(dimsOut.y) || outZ >= i32(dimsOut.z)) {
    return;
  }

  // Convert output voxel to normalized texture coordinates (0-1), center of voxel
  let outUVW = (vec3<f32>(f32(outX), f32(outY), f32(outZ)) + 0.5) / vec3<f32>(dimsOut);

  // Transform from output texture space to input texture space via matrix
  let outPos = vec4<f32>(outUVW, 1.0);
  let inU = dot(u.mtxRow0, outPos);
  let inV = dot(u.mtxRow1, outPos);
  let inW = dot(u.mtxRow2, outPos);

  // Check bounds - set transparent if outside input volume
  if (inU < 0.0 || inU > 1.0 ||
      inV < 0.0 || inV > 1.0 ||
      inW < 0.0 || inW > 1.0) {
    textureStore(rgbaOut, vec3<i32>(outX, outY, outZ), vec4<f32>(0.0, 0.0, 0.0, 0.0));
    return;
  }

  // Convert normalized coords to texel indices (nearest neighbor, matching WebGL2)
  let dimsIn = vec3<f32>(textureDimensions(scalarTex));
  let texelCoord = vec3<i32>(clamp(vec3<f32>(inU, inV, inW) * dimsIn, vec3<f32>(0.0), dimsIn - vec3<f32>(1.0)));

  // Fetch scalar and cast to f32
  let texel = textureLoad(scalarTex, texelCoord, 0);
  let val = f32(texel.r);

  // Calibration: calibrated = raw * slope + intercept
  let slope = u.params.x;
  let intercept = u.params.y;
  let calmin = u.params.z;
  let calmax = u.params.w;
  let calminNeg = u.negParams.x;
  let calmaxNeg = u.negParams.y;
  let isAlphaThreshold = u.negParams.z;
  let isColorbarFromZero = u.negParams.w;
  let f = val * slope + intercept;

  // Label colormap: discrete integer index → LUT color
  let isLabel = u.flags.y;
  if (isLabel > 0.5) {
    let rawLabel = i32(round(f));
    // Index 0 is always unlabeled (air/background) → transparent
    if (rawLabel == 0) {
      textureStore(rgbaOut, vec3<i32>(outX, outY, outZ), vec4<f32>(0.0));
      return;
    }
    // Outline mode: keep only voxels on a region boundary. Probe the six
    // neighbours \`outline\` input voxels away; if every one carries the same
    // label this voxel is interior, so drop it and let the anatomy show
    // through. Neighbours are clamped to the volume, so a region touching the
    // volume edge has no border there. Mirrors the WebGL2 orient shader.
    let outline = u.modFlags.y;
    if (outline > 0.0) {
      let d = i32(max(1.0, round(outline)));
      let hi = vec3<i32>(dimsIn) - vec3<i32>(1);
      var isBoundary = false;
      for (var axis = 0; axis < 3; axis = axis + 1) {
        for (var s = -1; s <= 1; s = s + 2) {
          var probe = texelCoord;
          probe[axis] = clamp(probe[axis] + s * d, 0, hi[axis]);
          let nRaw = f32(textureLoad(scalarTex, probe, 0).r) * slope + intercept;
          if (i32(round(nRaw)) != rawLabel) {
            isBoundary = true;
          }
        }
      }
      if (!isBoundary) {
        textureStore(rgbaOut, vec3<i32>(outX, outY, outZ), vec4<f32>(0.0));
        return;
      }
    }
    let labelMin = u.flags.z;
    let labelWidth = u.flags.w;
    let labelIdx = rawLabel - i32(labelMin);
    let clampedIdx = clamp(labelIdx, 0, i32(labelWidth) - 1);
    // The LUT wraps into rows of 256 (LABEL_LUT_WIDTH in NVOrient.ts).
    var labelColor = textureLoad(colorMap, vec2<i32>(clampedIdx % 256, clampedIdx / 256), 0);
    let overlayOpacityLabel = u.flags.x;
    if (overlayOpacityLabel > 0.0) {
      labelColor.a *= overlayOpacityLabel;
    }
    textureStore(rgbaOut, vec3<i32>(outX, outY, outZ), labelColor);
    return;
  }

  // Positive colormap
  var mn = calmin;
  var mx = calmax;
  if (isAlphaThreshold > 0.5 || isColorbarFromZero > 0.5) {
    mn = 0.0;
  }
  var r = max(0.00001, abs(mx - mn));
  mn = min(mn, mx);
  var txl = (f - mn) / r;
  if (f > mn) {
    txl = max(txl, 2.0 / 256.0);
  }
  var color = textureSampleLevel(colorMap, samp, vec2<f32>(clamp(txl, 0.0, 1.0), 0.5), 0.0);

  // Negative colormap
  mn = calminNeg;
  mx = calmaxNeg;
  if (isAlphaThreshold > 0.5 || isColorbarFromZero > 0.5) {
    mx = 0.0;
  }
  if (calminNeg < calmaxNeg && f < mx) {
    r = max(0.00001, abs(mx - mn));
    mn = min(mn, mx);
    txl = 1.0 - (f - mn) / r;
    txl = max(txl, 2.0 / 256.0);
    color = textureSampleLevel(colorMapNeg, samp, vec2<f32>(clamp(txl, 0.0, 1.0), 0.5), 0.0);
  }

  // Overlay: make alpha binary (fully opaque or fully transparent), unless the
  // overlay is a stacked channel, which keeps its colormap's alpha ramp
  let overlayOpacity = u.flags.x;
  if (overlayOpacity > 0.0 && u.modFlags.z < 0.5) {
    color.a = step(0.00001, color.a);
  }

  // Alpha threshold effects
  if (isAlphaThreshold > 0.5) {
    if (calminNeg != calmaxNeg && f < 0.0 && f > calmaxNeg) {
      color.a = pow(-f / -calmaxNeg, 2.0);
    } else if (f > 0.0 && calmin > 0.0) {
      color.a *= pow(f / calmin, 2.0);
    }
  } else if (isColorbarFromZero > 0.5) {
    if (calminNeg != calmaxNeg && f < 0.0 && f > calmaxNeg) {
      color.a = 0.0;
    } else if (f > 0.0 && calmin > 0.0 && f < calmin) {
      color.a = 0.0;
    }
  }

  // Modulation: scale RGB (mode 1) or alpha (mode 2) by another volume.
  let modMode = i32(u.modFlags.x);
  if (modMode > 0) {
    let mPos = vec4<f32>(outUVW, 1.0);
    let mU = dot(u.modMtxRow0, mPos);
    let mV = dot(u.modMtxRow1, mPos);
    let mW = dot(u.modMtxRow2, mPos);
    var w = 0.0;
    if (mU >= 0.0 && mU <= 1.0 && mV >= 0.0 && mV <= 1.0 && mW >= 0.0 && mW <= 1.0) {
      let modDims = vec3<f32>(textureDimensions(modTex));
      let mc = vec3<i32>(clamp(vec3<f32>(mU, mV, mW) * modDims, vec3<f32>(0.0), modDims - vec3<f32>(1.0)));
      w = textureLoad(modTex, mc, 0).r;
    }
    if (modMode == 1) {
      color = vec4<f32>(color.rgb * w, color.a);
    } else {
      color.a = color.a * w;
    }
  }

  // Bake overlay opacity into alpha for pre-integration
  if (overlayOpacity > 0.0) {
    color.a *= overlayOpacity;
  }

  textureStore(rgbaOut, vec3<i32>(outX, outY, outZ), color);
}
`,Hn=192;function Un(e,t){return we(t,e.limits.maxTextureDimension3D,`WebGPU`)}function Wn(e){return typeof SharedArrayBuffer<`u`&&e.buffer instanceof SharedArrayBuffer?new Uint8Array(e):e}function q(e,t){let n=Gn(t),r=e.createTexture({size:n,format:`r32float`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return Kn(e,r,t),r}function Gn(e){return e?[e.dims[0],e.dims[1],e.dims[2]]:[1,1,1]}function Kn(e,t,n){let r=Gn(n),i=n?n.weight:new Float32Array([1]);e.queue.writeTexture({texture:t},i,{bytesPerRow:r[0]*4,rowsPerImage:r[1]},r)}function qn(e,t){let[n,r,i]=Gn(t);return e.width===n&&e.height===r&&e.depthOrArrayLayers===i}var J=/* @__PURE__ */ new WeakMap;function Jn(e,t){let n=J.get(e);if(n||(n={},J.set(e,n)),n[t])return n[t];let r=Vn,i=`uint`;t===`float`?(r=r.replaceAll(`texture_3d<u32>`,`texture_3d<f32>`),i=`unfilterable-float`):t===`sint`&&(r=r.replaceAll(`texture_3d<u32>`,`texture_3d<i32>`),i=`sint`);let a=e.createShaderModule({code:r}),o=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.COMPUTE,buffer:{type:`uniform`}},{binding:1,visibility:GPUShaderStage.COMPUTE,texture:{sampleType:i,viewDimension:`3d`}},{binding:2,visibility:GPUShaderStage.COMPUTE,texture:{viewDimension:`2d`}},{binding:3,visibility:GPUShaderStage.COMPUTE,storageTexture:{format:`rgba8unorm`,viewDimension:`3d`}},{binding:4,visibility:GPUShaderStage.COMPUTE,sampler:{type:`filtering`}},{binding:5,visibility:GPUShaderStage.COMPUTE,texture:{viewDimension:`2d`}},{binding:6,visibility:GPUShaderStage.COMPUTE,texture:{sampleType:`unfilterable-float`,viewDimension:`3d`}}]}),s=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[o]}),compute:{module:a,entryPoint:`main`}});return n[t]={pipeline:s,layout:o},n[t]}function Yn(e,t){return e.createTexture({size:[t[0],t[1],t[2]],format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC})}function Xn(e,t,n,r){e.queue.writeTexture({texture:t},Wn(n),{bytesPerRow:r[0]*4,rowsPerImage:r[1]},[r[0],r[1],r[2]])}function Zn(e,t){let{rgbaData:n,texDims:r}=Ge(t),i=Yn(e,r);return Xn(e,i,n,r),i}function Qn(e,t,n){return je(t,n,t=>Yn(e,t),(t,n,r)=>Xn(e,t,n,r),e=>e.destroy())}function $n(e){e?.texture.destroy()}function er(e){if(e===2)return{format:`r8uint`,pipelineType:`uint`,bytesPerVoxel:1};if(e===256)return{format:`r8sint`,pipelineType:`sint`,bytesPerVoxel:1};if(e===4)return{format:`r16sint`,pipelineType:`sint`,bytesPerVoxel:2};if(e===8)return{format:`r32sint`,pipelineType:`sint`,bytesPerVoxel:4};if(e===16||e===32)return{format:`r32float`,pipelineType:`float`,bytesPerVoxel:4};if(e===512)return{format:`r16uint`,pipelineType:`uint`,bytesPerVoxel:2};if(e===768)return{format:`r32uint`,pipelineType:`uint`,bytesPerVoxel:4};throw Error(`Unsupported NIfTI datatype ${e}`)}async function tr(e,t){if(t.colormapLabel!==null&&t.colormapLabel!==void 0){let n=F(t)?.lut;if(!n)throw Error(`Label colormap LUT is undefined`);let r=Ye(n),i=e.createTexture({size:[r.width,r.height,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return e.queue.writeTexture({texture:i},r.data,{bytesPerRow:r.width*4,rowsPerImage:r.height},[r.width,r.height]),{colormapTexture:i,negativeColormapTexture:i,hasNegativeColormap:!1,sampler:e.createSampler({magFilter:`nearest`,minFilter:`nearest`})}}let n=await Xt(e,s(t.colormap,t.isColormapInverted)),r=!!(t.colormapNegative&&t.colormapNegative.length>0);return{colormapTexture:n,negativeColormapTexture:r?await Xt(e,s(t.colormapNegative,t.isColormapInverted)):n,hasNegativeColormap:r,sampler:e.createSampler({magFilter:`linear`,minFilter:`linear`})}}function nr(e,t){return e.createTexture({size:[t[0],t[1],t[2]],format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.STORAGE_BINDING|GPUTextureUsage.COPY_SRC})}function rr(e,t,n){return e.createBindGroup({layout:t,entries:[{binding:0,resource:{buffer:n.uniformBuffer}},{binding:1,resource:n.sourceTexture.createView()},{binding:2,resource:n.colormapTexture.createView()},{binding:3,resource:n.outputTexture.createView()},{binding:4,resource:n.sampler},{binding:5,resource:n.negativeColormapTexture.createView()},{binding:6,resource:n.modTexture.createView()}]})}function ir(e,t,n,r){let i=e.createCommandEncoder(),a=i.beginComputePass();a.setPipeline(t),a.setBindGroup(0,n),a.dispatchWorkgroups(Math.ceil(r[0]/8),Math.ceil(r[1]/8),Math.ceil(r[2]/4)),a.end(),e.queue.submit([i.finish()])}function Y(e,t,n,r,i,a=null,o=!1,s=!0){let c=/* @__PURE__ */ new ArrayBuffer(Hn),l=new DataView(c);for(let e=0;e<16;e++)l.setFloat32(e*4,r[e],!0);let u=A(n,i);l.setFloat32(64,u.slope,!0),l.setFloat32(68,u.intercept,!0),l.setFloat32(72,u.calMin,!0),l.setFloat32(76,u.calMax,!0),l.setFloat32(80,u.mnNeg,!0),l.setFloat32(84,u.mxNeg,!0),l.setFloat32(88,u.isAlphaThreshold,!0),l.setFloat32(92,u.isColorbarFromZero,!0),l.setFloat32(96,u.overlayOpacity,!0),l.setFloat32(100,u.isLabel,!0),l.setFloat32(104,u.labelMin,!0),l.setFloat32(108,u.labelWidth,!0);let d=a?a.mtx:ge;for(let e=0;e<16;e++)l.setFloat32(112+e*4,d[e],!0);l.setFloat32(176,a?a.mode:0,!0),l.setFloat32(180,s?u.atlasOutline:0,!0),l.setFloat32(184,o||n.isColormapAlphaKept?1:0,!0),e.queue.writeBuffer(t,0,c)}function ar(e){e&&(e.sourceTexture.destroy(),e.outputTexture.destroy(),e.uniformBuffer.destroy(),e.colormapTexture.destroy(),e.hasNegativeColormap&&e.negativeColormapTexture.destroy(),e.modTexture.destroy())}function or(e,t,n,r,i){if(!n.img)throw Error(`overlay2Texture: missing image data`);let a=(n.frame4D??0)*n.nVox3D*i,o=n.nVox3D*i,s=new Uint8Array(n.img.buffer,n.img.byteOffset+a,o);e.queue.writeTexture({texture:t},Wn(s),{bytesPerRow:Math.floor(r[0]*i),rowsPerImage:r[1]},r)}async function sr(t,n,r,i,a=1,o=null,s=null,c=!1){if(s=Un(t,s),!n.dimsRAS||!r.dimsRAS)throw Error(`overlay2Texture: missing dimsRAS`);if(!n.img)throw Error(`overlay2Texture: missing image data`);let{format:l,pipelineType:u,bytesPerVoxel:d}=er(n.hdr.datatypeCode),f=[n.dims[1],n.dims[2],n.dims[3]],p=[r.dimsRAS[1],r.dimsRAS[2],r.dimsRAS[3]],m=n.frame4D??0,h=ze(n),g=s?s.key:``;if(o&&o.datatypeCode===n.hdr.datatypeCode&&o.pipelineType===u&&o.frame4D===m&&o.image===n.img&&e(o.dimsIn,f)&&e(o.dimsOut,p)&&o.colormapKey===h&&(o.modKey===g||qn(o.modTexture,s))){let e=n._dataVersion??0;return o.dataVersion!==e&&(or(t,o.sourceTexture,n,f,d),o.dataVersion=e),o.modKey!==g&&(Kn(t,o.modTexture,s),o.modKey=g),Y(t,o.uniformBuffer,n,i,a,s,c),o}ar(o);let _=Jn(t,u),v=t.createTexture({size:f,format:l,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});or(t,v,n,f,d);let y=n.img,b=n._dataVersion??0,x=t.createBuffer({size:Hn,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});Y(t,x,n,i,a,s,c);let S=q(t,s),C=nr(t,p),w=await tr(t,n),T=rr(t,_.layout,{uniformBuffer:x,sourceTexture:v,outputTexture:C,modTexture:S,...w});return{sourceTexture:v,outputTexture:C,uniformBuffer:x,...w,bindGroup:T,dimsIn:f,dimsOut:p,datatypeCode:n.hdr.datatypeCode,frame4D:m,colormapKey:h,image:y,dataVersion:b,pipelineType:u,modTexture:S,modKey:g}}function cr(e,t){ir(e,Jn(e,t.pipelineType).pipeline,t.bindGroup,t.dimsOut)}async function lr(e,t,n,r,i=1,a,o=null,s=null,c=!1){if(o=Un(e,o),!t.dimsRAS||!n.dimsRAS)throw Error(`overlay2Texture: missing dimsRAS`);if(!t.img)throw Error(`overlay2Texture: missing image data`);let l=t.hdr.datatypeCode;if(l===2304||l===128)return Zn(e,t);let{format:u,pipelineType:d,bytesPerVoxel:f}=er(l),p=[t.dims[1],t.dims[2],t.dims[3]],m=a?[a[0],a[1],a[2]]:[n.dimsRAS[1],n.dimsRAS[2],n.dimsRAS[3]],h=Jn(e,d),g=e.createTexture({size:p,format:u,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});or(e,g,t,p,f);let _=e.createBuffer({size:Hn,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});Y(e,_,t,r,i,o,c);let v=s??q(e,o),y=nr(e,m),b=await tr(e,t),x=rr(e,h.layout,{uniformBuffer:_,sourceTexture:g,outputTexture:y,modTexture:v,...b});return ir(e,h.pipeline,x,m),await e.queue.onSubmittedWorkDone(),g.destroy(),s||v.destroy(),b.colormapTexture.destroy(),b.hasNegativeColormap&&b.negativeColormapTexture.destroy(),_.destroy(),y}async function ur(e,t,n,r,i,a=1,o=null){o=Un(e,o);let[s,c,l]=i.volumeDims,u=[],d=o?q(e,o):null;try{for(let f of i.chunks){let[i,p,m]=f.texOrigin,[h,g,_]=f.texDims,v=[h/s,g/c,_/l],y=[i/s,p/c,m/l];u.push(await lr(e,t,n,ce(r,v,y),a,f.texDims,ae(o,v,y),d))}}finally{d?.destroy()}return u}var dr=`
@group(0) @binding(0) var background: texture_3d<f32>;
@group(0) @binding(1) var overlayIn: texture_3d<f32>;
@group(0) @binding(2) var overlayOut: texture_storage_3d<rgba8unorm, write>;

@compute @workgroup_size(8, 8, 4)
fn main(@builtin(global_invocation_id) gid: vec3u) {
    let dims = textureDimensions(background, 0);
    if (gid.x >= dims.x || gid.y >= dims.y || gid.z >= dims.z) { return; }
    let coord = vec3i(gid);
    let bg = textureLoad(background, coord, 0);
    let ov = textureLoad(overlayIn, coord, 0);
    if (bg.a == 0.0) {
        textureStore(overlayOut, coord, vec4f(ov.rgb, 0.0));
    } else {
        textureStore(overlayOut, coord, ov);
    }
}
`;function fr(e){let t=J.get(e);if(t||(t={},J.set(e,t)),t.mask)return t.mask;let n=e.createShaderModule({code:dr}),r=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.COMPUTE,texture:{viewDimension:`3d`}},{binding:1,visibility:GPUShaderStage.COMPUTE,texture:{viewDimension:`3d`}},{binding:2,visibility:GPUShaderStage.COMPUTE,storageTexture:{format:`rgba8unorm`,viewDimension:`3d`}}]}),i=e.createComputePipeline({layout:e.createPipelineLayout({bindGroupLayouts:[r]}),compute:{module:n,entryPoint:`main`}});return t.mask={pipeline:i,layout:r},t.mask}async function pr(e,t,n){let r=[n.width,n.height,n.depthOrArrayLayers],i=fr(e),a=nr(e,r),o=e.createBindGroup({layout:i.layout,entries:[{binding:0,resource:t.createView()},{binding:1,resource:n.createView()},{binding:2,resource:a.createView()}]});return ir(e,i.pipeline,o,r),await e.queue.onSubmittedWorkDone(),a}function mr(e){J.delete(e),Dt(e)}function hr(e){return e.createTexture({size:[1,1,1],format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING})}function gr(e,t,n){let r=/* @__PURE__ */ new ArrayBuffer(68),i=new DataView(r);for(let e=0;e<16;e++)i.setFloat32(e*4,n.mtx[e],!0);i.setFloat32(64,n.mode,!0),e.queue.writeBuffer(t,112,r)}async function _r(e,t,n,r){let{format:i,pipelineType:a}=er(n),o=Jn(e,a),s=e.createBuffer({size:192,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST});Y(e,s,t,ge,0,null,!1,!1);let c=await tr(e,t),l=q(e,r);return{format:i,cached:o,uniformBuffer:s,...c,modTexture:l}}async function vr(e,t,n,r=()=>!0,i=null,a=null){let o=t.hdr.datatypeCode,s=Ve(o),c=s?o===128?3:4:er(o).bytesPerVoxel,l=be(t,n,e.limits.maxTextureDimension3D,`WebGPU`,c,i,a),u=s?null:await _r(e,t,o,l.modulation);return Be(l,n,r,{uploadRgba:(t,n)=>{let r=e.createTexture({size:n.texDims,format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC});return e.queue.writeTexture({texture:r},t,{bytesPerRow:n.texDims[0]*4,rowsPerImage:n.texDims[1]},n.texDims),r},uploadScalar:async(t,n,r)=>{let i=u,a=e.createTexture({size:n.texDims,format:i.format,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});e.queue.writeTexture({texture:a},t,{bytesPerRow:n.texDims[0]*c,rowsPerImage:n.texDims[1]},n.texDims);let o=nr(e,n.texDims);r&&gr(e,i.uniformBuffer,r);let s=rr(e,i.cached.layout,{uniformBuffer:i.uniformBuffer,sourceTexture:a,colormapTexture:i.colormapTexture,outputTexture:o,sampler:i.sampler,negativeColormapTexture:i.negativeColormapTexture,modTexture:i.modTexture});return ir(e,i.cached.pipeline,s,n.texDims),await e.queue.onSubmittedWorkDone(),a.destroy(),o},computeGradient:t=>Yt(e,t),emptyGradient:()=>hr(e),dispose:()=>{u&&(u.uniformBuffer.destroy(),u.colormapTexture.destroy(),u.hasNegativeColormap&&u.negativeColormapTexture.destroy(),u.modTexture.destroy())}},`orientChunked`)}function yr(e){Ke(e,e=>e.destroy())}var br=`// Render-specific functions (preamble is prepended by render.ts from volumeShaderLib)

// Fine-march iteration ceiling. Sized for the maximum sample rate (4) at the old
// one-sample-per-voxel budget of 2048 steps; every loop exits on ray length long
// before this, so the ceiling costs nothing at the common rates.
const MAX_FINE_STEPS: i32 = 8192;

// Pipeline-overridable specialization flags (see view/NVRenderVariant.ts). Each
// is ANDed with the runtime test it guards; false lets the compiler drop that
// code. The defaults give the generic shader.
override HAS_CLIP: bool = true;
override IS_CUTAWAY: bool = true;
override IS_MIP: bool = true;
override CUBIC: bool = true;
override NEEDS_GRADIENT: bool = true;
override HAS_OVERLAY: bool = true;
override HAS_PAQD: bool = true;
override HAS_DRAWING: bool = true;
override CHUNKED: bool = true;
override IS_SLICES: bool = true;

// Step-size opacity correction 1 - (1 - a)^e. e is 1 / sampleRate for every
// full sample, so the common rates skip pow().
fn stepCorrectAlpha(a: f32, e: f32) -> f32 {
    if (abs(e - 1.0) < 1e-4) { return a; }
    if (abs(e - 0.5) < 1e-4) { return 1.0 - sqrt(1.0 - a); }
    return 1.0 - pow(1.0 - a, e);
}

// In-shader layer-gradient constants, used by the overlay and drawing passes
// (neither has a precomputed gradient texture the way the background does).
//
// Three estimators, selected at runtime by params.layerGradMode, which the
// controller drives through volumeLayerGradientMode / LAYER_GRADIENT_MODE:
//   0 CENTRAL  the legacy 6-tap central difference at a hand-tuned offset
//   1 BLOB     the Gaussian-blob derivative (see layerGradBlob)
//   2 SOBEL8   the 8-corner Sobel the old niivue precomputes with
//
// The rest are shader authoring choices rather than runtime knobs. SIGMA is the
// width, in voxels, of the Gaussian blob the layer is reconstructed with; it is
// the only knob for mode 1, since both tap radii and their weights derive from
// it. DIAGONALS adds the four body-diagonal directions to the three axes (mode
// 1 only). OFFSET is used by mode 0 only. EPSILON is the magnitude below which
// gradient normalization is unreliable.
const LAYER_GRAD_CENTRAL: i32 = 0;
const LAYER_GRAD_BLOB: i32 = 1;
const LAYER_GRAD_SOBEL8: i32 = 2;
const LAYER_GRAD_SIGMA: f32 = 1.0;
const LAYER_GRAD_DIAGONALS: bool = true;
const LAYER_GRAD_OFFSET: f32 = 1.5;
const LAYER_GRAD_EPSILON: f32 = 1e-6;

// Weighted scalar projection of a layer's RGBA. Luminance weights on RGB
// distinguish distinct label/channel colors; heavy alpha weight (2.0) makes
// background→layer transitions dominate. Switched from length(rgba) which
// missed label-to-label boundaries when two labels had similar-magnitude
// RGBA vectors (common when labels share alpha=255 and differ only in hue).
fn layerScalar(c: vec4f) -> f32 {
    return dot(c, vec4f(0.299, 0.587, 0.114, 2.0));
}

// Central difference of \`tex\` along one antipodal pair. \`off\` is a half-offset
// in full-volume [0,1] units; chunkTexCoord maps it into the per-chunk texture
// so the stencil width stays correct for a chunked layer. Sign convention is
// value(+dir) - value(-dir), matching the precomputed volume gradient's
// inward-pointing normals.
fn layerPairDiff(tex: texture_3d<f32>, p: vec3f, off: vec3f) -> f32 {
    let a = layerScalar(textureSampleLevel(tex, tex_sampler, chunkTexCoord(p + off), 0.0));
    let b = layerScalar(textureSampleLevel(tex, tex_sampler, chunkTexCoord(p - off), 0.0));
    return a - b;
}

// Radial envelope of a Gaussian's derivative. For g(r) = exp(-r^2 / (2 s^2)),
// grad g = -(r / s^2) g(r), so the magnitude goes as r * g(r). The 1 / s^2 is
// a common factor over every direction and the result is normalized, so it is
// dropped. Peaks at r == s, which is where the diagonal shell samples.
fn blobWeight(r: f32, s: f32) -> f32 {
    return r * exp(-(r * r) / (2.0 * s * s));
}

// Legacy estimator: a 6-tap central difference at a hand-tuned 1.5-voxel
// offset -- three axes, no diagonals. The default, and what NiiVue has always
// drawn.
fn layerGradCentral(tex: texture_3d<f32>, p: vec3f) -> vec3f {
    let dv = LAYER_GRAD_OFFSET / params.volumeTexDimsFull.xyz;
    return vec3f(
        layerPairDiff(tex, p, vec3f(dv.x, 0.0, 0.0)),
        layerPairDiff(tex, p, vec3f(0.0, dv.y, 0.0)),
        layerPairDiff(tex, p, vec3f(0.0, 0.0, dv.z))
    );
}

// Gaussian-blob gradient.
//
// Treat the layer as a sum of radially symmetric Gaussian basis functions
// rather than a lattice of point samples. That reconstruction differentiates
// analytically — d(f * g) = f * dg — so the gradient of the smoothed field
// is a radially weighted sum of directional central differences, with no
// finite-difference stencil left to hand-tune. Every tap radius and weight
// falls out of LAYER_GRAD_SIGMA.
//
// Directions come in antipodal pairs, so each costs 2 fetches and contributes
// dir * (f(p + r*dir) - f(p - r*dir)). Two shells:
//
//   axes (6 fetches). The 1D DoG correlation weight is w(t) = t * g(t), so the
//   taps at t = 1 and t = 2 voxels both carry positive weight. Same-sign
//   neighbouring taps fold into a SINGLE linear fetch: sampling at
//   (1*w1 + 2*w2) / (w1 + w2) with weight (w1 + w2) reproduces both, because
//   the sampler lerps linearly between those two texels. So a 2-tap-per-side
//   DoG costs exactly what the 1-tap central difference did. Worth noting the
//   fold radius at s = 1 is 1.31, which is what the legacy 1.5 was reaching
//   for by hand.
//
//   body diagonals (8 fetches, LAYER_GRAD_DIAGONALS). One tap per side at
//   r = s, the peak of r * g(r). These carry no folding trick: an off-axis
//   trilinear fetch is not a 1D lerp, so the two-into-one identity does not
//   hold. They are what buys isotropy, and they are the whole of the win: on an
//   analytic sphere the axis shell alone only takes the mean angular error from
//   0.80 to 0.62 degrees, while adding the diagonals takes it to 0.20.
//
//   Where that error lives is worth stating precisely, because it is easy to
//   guess wrong. It is NOT largest along the diagonals. Every estimator here is
//   EXACT on the axes, the face diagonals, and the body diagonals alike — those
//   are symmetry directions of both the stencil and the sphere, so the tap
//   errors cancel. The error appears in the generic directions BETWEEN them,
//   and that is what the extra shell suppresses (1.53 to 0.49 degrees on one
//   such direction). So the artifact to look for is not facets pointing down
//   the diagonals but a smooth angular ripple with zeros at the symmetry axes.
//
// Both shells are individually isotropic in their second moment (3 axes give
// I, 4 body diagonals give (4/3)I), so they combine without a correction
// matrix. Each shell is divided by its own radius to put the two finite
// differences on a common scale before they are summed.
//
// The taps always go through the LINEAR sampler, even when the layer itself is
// ray-marched with nearest, so each is a trilinear blend of 8 texels. Note
// that p is an arbitrary ray position rather than a texel center, so the fold
// is an approximation there rather than an identity; the extra smoothing that
// costs is the same smoothing the legacy path already relied on.
fn layerGradBlob(tex: texture_3d<f32>, p: vec3f) -> vec3f {
    let s = LAYER_GRAD_SIGMA;
    // One voxel in full-volume [0,1] units. Componentwise, so a voxel-space
    // direction stays that direction after the anisotropic texture scaling.
    let vox = 1.0 / params.volumeTexDimsFull.xyz;

    let w1 = blobWeight(1.0, s);
    let w2 = blobWeight(2.0, s);
    let rAx = (w1 + 2.0 * w2) / (w1 + w2);
    let kAx = (w1 + w2) / rAx;
    let ax = rAx * vox;
    var grad = kAx * vec3f(
        layerPairDiff(tex, p, vec3f(ax.x, 0.0, 0.0)),
        layerPairDiff(tex, p, vec3f(0.0, ax.y, 0.0)),
        layerPairDiff(tex, p, vec3f(0.0, 0.0, ax.z))
    );

    if (LAYER_GRAD_DIAGONALS) {
        let rDg = s;
        let kDg = blobWeight(rDg, s) / rDg;
        let u = 1.0 / sqrt(3.0);
        let d0 = vec3f(u, u, u);
        let d1 = vec3f(u, u, -u);
        let d2 = vec3f(u, -u, u);
        let d3 = vec3f(u, -u, -u);
        let dg = rDg * vox;
        grad += kDg * (
            d0 * layerPairDiff(tex, p, d0 * dg)
            + d1 * layerPairDiff(tex, p, d1 * dg)
            + d2 * layerPairDiff(tex, p, d2 * dg)
            + d3 * layerPairDiff(tex, p, d3 * dg));
    }
    return grad;
}

// The old niivue's estimator: an 8-corner Sobel, i.e. the four body-diagonal
// antipodal pairs at (+-1,+-1,+-1) voxels and no axis taps at all. It is the
// exact mirror of the legacy central difference, which uses the three axes and
// no diagonals -- and it is the better half of that trade (0.68 vs 0.80 degrees
// mean angular error on an analytic sphere). The blob estimator uses both
// shells, which is where its 0.20 comes from.
//
// One caveat when comparing against upstream. There this stencil does NOT run
// on the raw layer: it runs as a precompute over a 27-tap prepass, and that
// prepass is a BLUR despite its name (its -d and +d terms carry the same sign;
// summing the three directional blurs it writes gives a hollow kernel with
// centre 0, faces 2, edges 4, corners 3). So the old pipeline is already a
// derivative of a smoothed field -- the same idea layerGradBlob derives
// analytically, done as two texture passes instead. That prepass is worth
// 0.68 -> 0.55 degrees, which this in-shader version does not have (216 taps
// per shaded sample is not a thing to do in a ray-march). Mode SOBEL8 is
// therefore slightly harsh on the old method, by a quarter of the gap it
// still loses by.
fn layerGradSobel8(tex: texture_3d<f32>, p: vec3f) -> vec3f {
    let vox = 1.0 / params.volumeTexDimsFull.xyz;
    let d0 = vec3f(1.0, 1.0, 1.0);
    let d1 = vec3f(1.0, 1.0, -1.0);
    let d2 = vec3f(1.0, -1.0, 1.0);
    let d3 = vec3f(1.0, -1.0, -1.0);
    return d0 * layerPairDiff(tex, p, d0 * vox)
        + d1 * layerPairDiff(tex, p, d1 * vox)
        + d2 * layerPairDiff(tex, p, d2 * vox)
        + d3 * layerPairDiff(tex, p, d3 * vox);
}

fn layerGrad(tex: texture_3d<f32>, p: vec3f, mode: i32) -> vec3f {
    if (mode == LAYER_GRAD_SOBEL8) { return layerGradSobel8(tex, p); }
    if (mode == LAYER_GRAD_BLOB) { return layerGradBlob(tex, p); }
    return layerGradCentral(tex, p);
}

// Matcap shade factor from the layer's own gradient at \`p\`. Returns
// vec3f(1.0) (no shading) when the gradient is degenerate.
fn layerShade(tex: texture_3d<f32>, p: vec3f, amount: f32) -> vec3f {
    let grad = layerGrad(tex, p, i32(params.layerGradMode));
    if (length(grad) <= LAYER_GRAD_EPSILON) { return vec3f(1.0); }
    let localNormal = normalize(grad);
    let norm3 = mat3x3f(params.normMtx[0].xyz, params.normMtx[1].xyz, params.normMtx[2].xyz);
    let n = norm3 * localNormal;
    // Flip X, not y. The gradient pass writes value(+dir) - value(-dir), which
    // points from dark to bright -- INTO the volume at a surface -- so the eye
    // -space normal here is the inward one, and u must count back from it.
    // v is already correct: v=0 is the image's top row (neither backend flips
    // on upload) and an inward normal at the top of an object has n.y < 0,
    // which lands on that row.
    //
    // Render a sphere with the matcap, which IS a photograph of a sphere, and
    // the screen must reproduce the image exactly. \`examples/vox.matcap.html\`
    // is set up to do that. Flipping y instead (as this did until 2026-09-22)
    // rotates the lighting 180 degrees; it reads as "lit from below" only
    // because the bundled matcaps are near left-right symmetric.
    let uv = vec2f(-n.x, n.y) * 0.5 + 0.5;
    let mc_rgb = textureSampleLevel(matcap, tex_sampler, uv, 0.0).rgb * (1.0 + (amount / 3.0));
    return mix(vec3f(1.0), mc_rgb, amount);
}

struct RayMarchResult {
    color: vec4f,
    firstHit: vec4f,
    farthest: f32,
}

// Shared fast+fine ray-march for overlay and drawing textures.
// Samples \`tex\` using \`samp\` (linear or nearest depending on caller).
// Sample positions are remapped through chunkTexCoord so a chunked layer
// (drawing) reads its per-chunk texture; identity for non-chunked layers.
// clipMode: 0 = ignore clip plane; 1 = solid clip (keep only [clipLo,clipHi]);
// 2 = cutaway clip (skip [clipLo,clipHi]). Lets the optional overlay passes be
// clipped with the base when clipPlaneOverlay is set, matching the background.
fn clipPassSkip(sampleA: f32, clipLo: f32, clipHi: f32, clipMode: f32) -> bool {
    if (clipMode < 0.5) { return false; }
    let inRange = (sampleA >= clipLo) && (sampleA <= clipHi);
    if (clipMode < 1.5) { return !inRange; } // solid: drop samples outside
    return inRange;                          // cutaway: drop samples inside
}

// A max projection shows the base volume's brightest sample in its colormap
// colour, as the slices do: alpha rises to the brightest channel, so a LUT whose
// opacity peaks below 1 (gray's 128) does not dim white bone to grey.
fn mipPremultiplied(rgbIn: vec3f, a: f32) -> vec4f {
    let rgb = min(rgbIn, vec3f(1.0));
    return vec4f(rgb, max(a, max(rgb.r, max(rgb.g, rgb.b))));
}

// shadeAmount > 0 lights every accumulated sample with a matcap driven by the
// layer's own in-shader gradient (see layerShade). Volumetric rather than
// surface shading: a translucent stack (e.g. many microscopy channels) needs
// each sample lit, not just the first hit. 0 leaves the layer unshaded, which
// is both the default and the drawing pass's behaviour (it shades at first hit
// after this returns).
// mip replaces OVER-compositing with a component-wise max on the premultiplied
// sample — maximum-intensity projection. Early termination is skipped in that
// mode since the whole ray must be marched to find the maximum.
fn rayMarchPass(
    tex: texture_3d<f32>, samp: sampler,
    start: vec3f, dir: vec3f, len: f32,
    deltaDir: vec4f, deltaDirFast: vec4f,
    ran: f32, earlyTermination: f32,
    clipLo: f32, clipHi: f32, clipMode: f32,
    shadeAmount: f32,
    // Display-gamma exponent for this layer's classified colour. Intensity-
    // derived layers pass params.invGamma; the drawing layer passes 1.0,
    // because its colours are categorical label swatches, not brightness.
    gammaExp: f32,
    // Step-size opacity exponent (see stepCorrectAlpha); 1.0 leaves alpha as is.
    alphaExp: f32,
    mip: bool
) -> RayMarchResult {
    var result: RayMarchResult;
    result.color = vec4f(0.0);
    result.firstHit = vec4f(2.0 * len);
    result.farthest = 0.0;

    let stepSize = deltaDir.w;
    var samplePos = vec4f(start + dir * (stepSize * ran), stepSize * ran);
    let samplePosStart = samplePos;
    // The skip probes one stride PAST the segment end (see fastLimit in main).
    let fastLimit = len + deltaDirFast.w;

    // Fast pass
    for (var j: i32 = 0; j < 1024; j++) {
        if (samplePos.a > fastLimit) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDirFast; continue; }
        let alpha = textureSampleLevel(tex, samp, chunkTexCoord(samplePos.xyz), 0.0).a;
        if (alpha >= 0.01) { break; }
        samplePos += deltaDirFast;
    }
    if (samplePos.a > fastLimit) { return result; }

    samplePos -= deltaDirFast;
    if (samplePos.a < 0.0) { samplePos = samplePosStart; }
    // Put the fine march back on the ray's deterministic lattice; the 1.9-voxel
    // fast stride would otherwise set its phase from the depth of the first hit.
    let snapped = snapToSampleLattice(samplePos.a, ran, stepSize);
    samplePos = vec4f(start + dir * snapped, snapped);

    // Fine pass
    for (var i: i32 = 0; i < MAX_FINE_STEPS; i++) {
        if (samplePos.a > len) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDir; continue; }
        let colorSample = textureSampleLevel(tex, samp, chunkTexCoord(samplePos.xyz), 0.0);
        if (colorSample.a >= 0.01) {
            if (result.firstHit.a > len) {
                result.firstHit = samplePos;
            }
            result.farthest = samplePos.a;
            var rgb = applyGamma(colorSample.rgb, gammaExp);
            if (shadeAmount > 0.0) {
                // colorSample.rgb is straight (non-premultiplied) here, so
                // clamping the lit colour to 1.0 keeps the premultiplied
                // product below alpha once it is multiplied in.
                rgb = min(rgb * layerShade(tex, samplePos.xyz, shadeAmount), vec3f(1.0));
            }
            let a = stepCorrectAlpha(colorSample.a, alphaExp);
            let premultiplied = vec4f(rgb * a, a);
            if (mip) {
                result.color = max(result.color, premultiplied);
            } else {
                result.color = (1.0 - result.color.a) * premultiplied + result.color;
                if (result.color.a > earlyTermination) { break; }
            }
        }
        samplePos += deltaDir;
    }
    return result;
}

// Specialized PAQD ray-march: samples raw PAQD data (nearest-neighbor),
// performs LUT lookup, probability blending, and alpha easing per sample.
fn rayMarchPaqd(
    tex: texture_3d<f32>, lut: texture_2d<f32>,
    start: vec3f, dir: vec3f, len: f32,
    deltaDir: vec4f, deltaDirFast: vec4f,
    ran: f32, earlyTermination: f32,
    paqdUni: vec4f,
    clipLo: f32, clipHi: f32, clipMode: f32,
    mip: bool
) -> RayMarchResult {
    var result: RayMarchResult;
    result.color = vec4f(0.0);
    result.firstHit = vec4f(2.0 * len);
    result.farthest = 0.0;

    let texDims = vec3f(textureDimensions(tex, 0));
    let stepSize = deltaDir.w;
    var samplePos = vec4f(start + dir * (stepSize * ran), stepSize * ran);
    let samplePosStart = samplePos;
    // The skip probes one stride PAST the segment end (see fastLimit in main).
    let fastLimit = len + deltaDirFast.w;

    // Fast pass: skip until prob1 > easing threshold t0
    let t0 = paqdUni[0];
    for (var j: i32 = 0; j < 1024; j++) {
        if (samplePos.a > fastLimit) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDirFast; continue; }
        // chunkTexCoord remaps into the per-chunk PAQD texture (identity when not chunked).
        let coord = vec3i(clamp(chunkTexCoord(samplePos.xyz) * texDims, vec3f(0.0), texDims - 1.0));
        let raw = textureLoad(tex, coord, 0);
        if (raw.b > t0) { break; }
        samplePos += deltaDirFast;
    }
    if (samplePos.a > fastLimit) { return result; }

    samplePos -= deltaDirFast;
    if (samplePos.a < 0.0) { samplePos = samplePosStart; }
    // Put the fine march back on the ray's deterministic lattice; the 1.9-voxel
    // fast stride would otherwise set its phase from the depth of the first hit.
    let snapped = snapToSampleLattice(samplePos.a, ran, stepSize);
    samplePos = vec4f(start + dir * snapped, snapped);

    // Fine pass: decode and accumulate PAQD colors
    for (var i: i32 = 0; i < MAX_FINE_STEPS; i++) {
        if (samplePos.a > len) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDir; continue; }
        let coord = vec3i(clamp(chunkTexCoord(samplePos.xyz) * texDims, vec3f(0.0), texDims - 1.0));
        let raw = textureLoad(tex, coord, 0);
        let prob1 = raw.b;
        let prob2 = raw.a;
        let total = prob1 + prob2;
        if (total > 0.004) {
            let idx1 = i32(round(raw.r * 255.0));
            let idx2 = i32(round(raw.g * 255.0));
            let c1 = textureLoad(lut, vec2i(clamp(idx1, 0, 255), 0), 0);
            let c2 = textureLoad(lut, vec2i(clamp(idx2, 0, 255), 0), 0);
            let w = prob2 / total;
            let rgb = mix(c1.rgb, c2.rgb, w);
            let alpha = paqdEaseAlpha(prob1, paqdUni);
            if (alpha >= 0.01) {
                if (result.firstHit.a > len) {
                    result.firstHit = samplePos;
                }
                result.farthest = samplePos.a;
                let premultiplied = vec4f(rgb * alpha, alpha);
                if (mip) {
                    result.color = max(result.color, premultiplied);
                } else {
                    result.color = (1.0 - result.color.a) * premultiplied + result.color;
                    if (result.color.a > earlyTermination) { break; }
                }
            }
        }
        samplePos += deltaDir;
    }
    return result;
}

// Depth-aware mixing of a ray-march result into the accumulated color.
fn depthAwareMix(
    colAcc: ptr<function, vec4f>,
    result: RayMarchResult,
    backNearest: f32,
    fragDepth: ptr<function, f32>,
    depthFactor: f32,
    mip: bool
) {
    if (result.color.a <= 0.001) { return; }
    // Maximum projection: the layers combine by the same max operation that
    // built each layer's own accumulation, so depth-weighted mixing (which
    // assumes OVER) does not apply. Depth still tracks the nearest hit.
    if (mip) {
        *colAcc = max(*colAcc, result.color);
        *fragDepth = min(*fragDepth, frac2ndc(result.firstHit.xyz));
        return;
    }
    var mixFactor = result.color.a;
    if ((*colAcc).a <= 0.0) {
        mixFactor = 1.0;
    } else if (result.farthest > backNearest) {
        var dx = min((result.farthest - backNearest) / 0.5, 1.0);
        dx = (*colAcc).a * pow(dx, depthFactor);
        mixFactor *= 1.0 - dx;
    }
    *colAcc = vec4f(mix((*colAcc).rgb, result.color.rgb, mixFactor), max((*colAcc).a, result.color.a));
    let passDepth = frac2ndc(result.firstHit.xyz);
    *fragDepth = min(*fragDepth, passDepth);
}

fn distance2Plane(samplePos: vec4f, clipPlane: vec4f) -> f32 {
    // treat clipPlane.a > 1 as "no clip" sentinel
    if (clipPlane.a > 1.0) {
        return 1000.0;
    }
    let n = clipPlane.xyz;
    let EPS = 1e-6;
    let nlen = length(n);
    if (nlen < EPS) {
        return 1000.0; // invalid plane normal
    }
    // signed plane value: dot(n, p-0.5) + a
    let signedDist = dot(n, samplePos.xyz - 0.5) - clipPlane.a;
    // perpendicular (Euclidean) distance is |signedDist| / |n|
    return abs(signedDist) / nlen;
}

// One layer-stack sample at a plane hit, blended in the order the 2D tiles use
// (see wgpu/slice.wgsl). Returns PREMULTIPLIED rgba; alpha 0 means the plane is
// transparent here, so whatever lies behind it shows through. Mirrored in
// gl/renderShader.ts -- keep the two in step.
// \`isLayer\` is the independent hi-res overlay cube draw: the bound texture is a
// LAYER, not the background, and the orient pass has already baked its opacity
// into the alpha -- so take the sample's own alpha rather than the background
// volume's \`opacity\`, which that draw passes as 1.
fn sampleSlice(pos: vec3f, isLayer: bool) -> vec4f {
    let volCoord = chunkTexCoord(pos);
    let bg = textureSampleLevel(volume, tex_sampler, volCoord, 0.0);
    // Exactly the 2D tiles' rule (slice.wgsl): the volume's own opacity, with a
    // voxel the colormap made fully transparent knocked out only under
    // isAlphaClipDark. Off, a plane is a solid slab and the nearest one wins,
    // which is what 0.6 always drew; on, only tissue is drawn and the planes
    // behind it show through.
    var a = params.backOpacity;
    if (alphaClipDark() && bg.a == 0.0) { a = 0.0; }
    // A layer carries its own baked opacity, and 2D clips dark on the
    // background only.
    if (isLayer) { a = bg.a; }
    var rgb = applyGamma(bg.rgb, params.invGamma);
    if (HAS_OVERLAY && textureDimensions(overlay, 0).x > 2) {
        let ov = textureSampleLevel(overlay, tex_sampler, volCoord, 0.0);
        let oa = a + ov.a * (1.0 - a);
        if (oa > 0.0) {
            rgb = mix(rgb, applyGamma(ov.rgb, params.invGamma), ov.a / oa);
            a = oa;
        }
    }
    if (HAS_PAQD && textureDimensions(paqd, 0).x > 2) {
        let pDims = vec3f(textureDimensions(paqd, 0));
        // Nearest for BOTH the label indices and the probabilities. The 2D tiles
        // sample the probabilities linearly, but the GL PAQD texture is
        // NEAREST-filtered, so a linear tap there would silently be nearest and
        // the two backends would drift.
        let raw = textureLoad(paqd, vec3i(clamp(volCoord * pDims, vec3f(0.0), pDims - 1.0)), 0);
        let total = raw.b + raw.a;
        if (total > 0.004) {
            let c1 = textureLoad(paqdLut, vec2i(clamp(i32(round(raw.r * 255.0)), 0, 255), 0), 0);
            let c2 = textureLoad(paqdLut, vec2i(clamp(i32(round(raw.g * 255.0)), 0, 255), 0), 0);
            let prgb = mix(c1.rgb, c2.rgb, raw.a / total);
            let palpha = paqdEaseAlpha(raw.b, params.paqdUniforms);
            if (palpha > 0.0) {
                let na = palpha + a * (1.0 - palpha);
                rgb = mix(rgb, prgb, palpha / max(na, 0.001));
                a = na;
            }
        }
    }
    if (HAS_DRAWING && textureDimensions(drawing, 0).x > 2) {
        let dDims = vec3f(textureDimensions(drawing, 0));
        let dc = textureLoad(drawing, vec3i(clamp(volCoord * dDims, vec3f(0.0), dDims - 1.0)), 0);
        if (dc.a > 0.0) {
            rgb = mix(rgb, dc.rgb, dc.a);
            a = max(a, dc.a);
        }
    }
    return vec4f(rgb * a, a);
}

@fragment
fn fragment_main(in: VertexOutput) -> FragmentOutput {
	let rayStart = in.vColor;
	var start = GetFrontPosition(rayStart);
	let backPosition = GetBackPosition(rayStart);
	let dirVec = backPosition - start;
	var len = length(dirVec);
	if (!(len > 0.0) || len > 3.0) {
		discard;
	}
	let dir = dirVec / len;
	// Step size is per-voxel of this brick's source level across the FULL cube
	// (not the chunk texture, which may include halo). Equals volumeTexDimsFull
	// for non-chunked/single-level draws; coarser for multi-LOD bricks so each
	// steps at its own resolution. sampleRate subdivides that step further to
	// keep the march above the reconstruction's Nyquist rate.
	let sampleRate = max(params.rayStepTexVox.w, 1.0);
	let texVox = params.rayStepTexVox.xyz * sampleRate;
	let lenVox = length(dirVec * texVox);
	if (lenVox < 0.5) {
		discard;
	}
	// Opacity (step-size) correction. A coarse multi-LOD brick takes fewer
	// samples along the ray, so without this it accumulates less alpha and
	// renders dimmer/more transparent than a fine brick of the same material —
	// a visible brightness seam at LOD boundaries. Rescale per-sample alpha to a
	// fixed reference density, the finest level at one sample per voxel, so
	// brightness is independent of both the brick's level and the sample rate.
	let fineLenVox = length(dirVec * params.volumeTexDimsFull.xyz);
	// refPerLen converts a ray-length thickness into reference steps (the finest
	// level at one sample per voxel). A coarse multi-LOD brick owns longer slabs
	// and needs its alpha scaled up; oversampling owns shorter ones and needs it
	// scaled down. Both directions are correct, so this is not clamped -- only
	// guarded away from zero for the pow() below.
	let refPerLen = max(fineLenVox, 1e-6) / max(len, 1e-6);
	// Save original ray for overlay passes (overlay ignores clip planes)
	let origStart = start;
	let origLen = len;
	// Handle clip plane color (negative alpha means color plane is inside volume)
	var clipPlaneColorX = params.clipPlaneColor;
	if (clipPlaneColorX.a < 0.0) {
		clipPlaneColorX.a = 0.0;
	}
	let chunkedDraw = CHUNKED && any(params.chunkSubSize.xyz < vec3f(0.999));
	// Independent hi-res overlay cube draw: composite as a flat translucent
	// layer over the base. Skip the opaque clip-surface treatment (AO, clip
	// plane colour) and matcap lighting; still respect clip-plane ray trimming
	// so the overlay is clipped together with the base.
	let overlayMode = CHUNKED && params.overlayLayerMode > 0.5;
	// Maximum-intensity projection: every pass takes a component-wise max of the
	// premultiplied sample instead of compositing OVER, and no pass may early-
	// terminate (the maximum can lie anywhere along the ray).
	let mip = IS_MIP && isRenderMode(RENDER_MODE_MAXIMUM);
	// --- Orthogonal slices (VOLUME_RENDER_MODE.SLICES) ---
	// No march: intersect the ray with the three crosshair planes and composite
	// the hits front to back. start/dir/len already come from this chunk's own
	// cube, so a chunked draw needs nothing extra. Mirrored in
	// gl/renderShader.ts -- keep the two in step.
	if (IS_SLICES && isRenderMode(RENDER_MODE_SLICES)) {
		let planes = sliceFrac();
		let NO_HIT = 1e20;
		var t = vec3f(NO_HIT);
		for (var k: i32 = 0; k < 3; k++) {
			if (abs(dir[k]) < 1e-8) { continue; }
			let tk = (planes[k] - start[k]) / dir[k];
			// Half-open [0, len): a hit on a chunk's exit face belongs to the
			// next chunk along the ray, not to both. The two cubes compute that
			// boundary from different ends, so the rule is only exact up to
			// rounding -- which never bites, because a crosshair plane sits at a
			// voxel CENTRE fraction and a chunk face sits on a voxel boundary.
			if (tk >= 0.0 && tk < len) { t[k] = tk; }
		}
		// Sorting network, nearest first.
		if (t.x > t.y) { let s = t.x; t.x = t.y; t.y = s; }
		if (t.y > t.z) { let s = t.y; t.y = t.z; t.z = s; }
		if (t.x > t.y) { let s = t.x; t.x = t.y; t.y = s; }
		var acc = vec4f(0.0);
		var firstHit = vec3f(0.0);
		var hasHit = false;
		for (var i: i32 = 0; i < 3; i++) {
			if (t[i] >= NO_HIT) { break; }
			let pos = start + dir * t[i];
			let c = sampleSlice(pos, overlayMode);
			if (c.a > 0.0) {
				if (!hasHit) { hasHit = true; firstHit = pos; }
				acc += (1.0 - acc.a) * c;
				if (acc.a > 0.999) { break; }
			}
		}
		if (!hasHit) { discard; }
		var sliceOut: FragmentOutput;
		sliceOut.color = acc * params.fadeAlpha;
		sliceOut.fragDepth = frac2ndc(firstHit);
		return sliceOut;
	}
	let stepSize = len / lenVox;
	let deltaDir = vec4f(dir * stepSize, stepSize);
	var localGradientAmount = select(params.gradientAmount, 0.0, overlayMode);
	var sampleRange = vec2f(0.0, len);
	let cutaway = IS_CUTAWAY && params.isClipCutaway > 0.5;
	var hasClip = false;
	if (HAS_CLIP) {
		for (var i: i32 = 0; i < MAX_CLIP_PLANES; i++) {
			clipSampleRange(dir, vec4f(start, 0.0), params.clipPlanes[i], &sampleRange, &hasClip);
		}
	}
	let isClip = HAS_CLIP && ((sampleRange.x > 0.0) || ((sampleRange.y < len) && (sampleRange.y > 0.0)));
	// Check if clip plane configuration eliminates background entirely
	var skipBackground = false;
	if (cutaway) {
		if (hasClip && sampleRange.x <= 0.0 && sampleRange.y >= len) {
			skipBackground = true;
		}
	} else {
		if (sampleRange.x >= sampleRange.y) {
			skipBackground = true;
		}
	}
	// A fully transparent background contributes no colour, so marching it
	// would only cost time and still claim the depth buffer and the clip
	// surface.
	if (params.backOpacity < (1.0 / 255.0)) {
		skipBackground = true;
	}
	// Shared values for all passes. Keep samples on a centered full-volume
	// lattice so adjacent chunks do not reset the ray phase at their seams.
	let origRan = raySamplePhase(origStart, stepSize);
	var ran = origRan;
	// The empty-space skip keeps striding ~1.9 voxels whatever the sample rate,
	// so oversampling does not also slow the skip and blow the iteration budget.
	let stepSizeFast = stepSize * 1.9 * sampleRate;
	let deltaDirFast = vec4f(dir * stepSizeFast, stepSizeFast);
	let earlyTermination = select(params.earlyTermination, 1.0, chunkedDraw);
	// --- Background passes ---
	var colAcc = vec4f(0.0);
	var firstHit = vec4f(2.0 * origLen);
	var bgHasHit = false;
	var fragDepth = 0.9999;
	var clipOffset = 0.0;
	var clipSurfaceHit = false;
	if (!skipBackground) {
		if (!cutaway && isClip && !overlayMode) {
			clipOffset = sampleRange.x;
			start += dir * sampleRange.x;
			len = sampleRange.y - sampleRange.x;
			let alpha = textureSampleLevel(volume, tex_sampler, chunkTexCoord(start.xyz), 0.0).a;
			let alpha1 = textureSampleLevel(volume, tex_sampler, chunkTexCoord(start.xyz - deltaDir.xyz), 0.0).a;
			if ((alpha > 0.01) && (alpha1 > 0.01)) {
				clipSurfaceHit = true;
			}
		}
		ran = raySamplePhase(start, stepSize);
		var samplePos = vec4f(start + dir * (stepSize * ran), stepSize * ran);
		// --- Background Fast Pass ---
		// The skip probes one stride PAST the segment end. Without this a chunk
		// whose only material lies in the last <1 fast stride never registers a
		// hit, so the whole cube contributes nothing and its exit face draws as a
		// dark line -- the seam grid at chunk / floor-cube boundaries. Probing
		// past the face reads halo (or clamp-to-edge) texels, which is safe: it
		// can only ever cause a false HIT, and the fine march that follows is
		// still clipped to [0, len], so an over-eager probe costs a few empty
		// samples and changes no output.
		let fastLimit = len + stepSizeFast;
		let samplePosStart = samplePos;
		for (var j: i32 = 0; j < 1024; j++) {
			if (samplePos.a > fastLimit) { break; }
			if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
				samplePos += deltaDirFast;
				continue;
			}
			let alpha = textureSampleLevel(volume, tex_sampler, chunkTexCoord(samplePos.xyz), 0.0).a;
			if (alpha >= 0.01) {
				break;
			}
			samplePos += deltaDirFast;
		}
		if (samplePos.a > fastLimit) {
			// Background fast pass found nothing — use clip plane color as fallback
			if (isClip && !chunkedDraw) {
				let clipAlpha = clipPlaneColorX.a;
				colAcc = vec4f(clipPlaneColorX.rgb * clipAlpha, clipAlpha);
			}
		} else {
			// Background fast pass found something
			if (cutaway && isClip && !overlayMode) {
				let dx = abs(sampleRange.x - samplePos.a);
				let dx2 = abs(sampleRange.y - samplePos.a);
				if (min(dx, dx2) < stepSizeFast) {
					clipSurfaceHit = true;
				}
			}
			if (clipSurfaceHit) {
				localGradientAmount = 0.0;
			}
			samplePos -= deltaDirFast;
			if (samplePos.a < 0.0) {
				samplePos = samplePosStart;
			}
			// Put the fine march back on the ray's deterministic lattice; the
			// 1.9-voxel fast stride would otherwise set its phase from the depth
			// of the first hit.
			let snappedBg = snapToSampleLattice(samplePos.a, ran, stepSize);
			samplePos = vec4f(start + dir * snappedBg, snappedBg);
			// --- Background Fine Pass ---
			// Each sample owns the slab [bLo, bHi) it is the midpoint of, clipped
			// to this brick's segment. The slabs therefore tile [0, len] EXACTLY,
			// so a brick contributes the optical depth of the ray length it
			// actually owns no matter where its sample lattice falls. Attributing
			// a fixed stepSize per sample instead only tiles when neighbouring
			// bricks share a lattice; at a LOD interface the step-D and step-2D
			// lattices do not nest and the boundary gains or loses up to ~1.5 fine
			// steps of material -- the bright and dark seams along level boundaries.
			var bLo = select(max(snappedBg - 0.5 * stepSize, 0.0), 0.0, snappedBg <= stepSize);
			let norm3 = mat3x3f(params.normMtx[0].xyz, params.normMtx[1].xyz, params.normMtx[2].xyz);
			// Three features read the precomputed gradient texture, and NONE of
			// them is on by default. Hoisted out of the loop because all three
			// terms are uniform over the draw (localGradientAmount is settled by
			// the fast pass above), so the branch is fully coherent -- every
			// fragment takes the same side. Skipping the fetch + normalize +
			// matcap tap when they are all off measures ~20% of the render.
			// Mirrored in gl/renderShader.ts.
			let needsGradient = NEEDS_GRADIENT && ((localGradientAmount > 0.0) || (params.gradientOpacity > 0.0) || (params.silhouettePower > 0.0));
			for (var fi: i32 = 0; fi < MAX_FINE_STEPS; fi++) {
				if (bLo >= len) { break; }
				// Clipped to len, so the final sample covers the trailing sliver
				// past the last lattice point; it reads into the halo, which
				// exists for it.
				let bHi = min(samplePos.a + 0.5 * stepSize, len);
				let slab = max(bHi - bLo, 0.0);
				bLo = bHi;
				if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
					samplePos += deltaDir;
					continue;
				}
				let volCoord = chunkTexCoord(samplePos.xyz);
				// Fine pass only. The fast skip pass stays trilinear: it only needs a
				// coarse alpha test, so paying 8 fetches there would be waste.
				var colorSample = textureSampleLevel(volume, tex_sampler, volCoord, 0.0);
				if (CUBIC && params.cubicFilter > 0.5) {
					colorSample = sampleTricubic(volume, tex_sampler, volCoord);
				}
				// Chunked draws only -- see the scaling note after this block. A MIP
				// sample's colour ignores its alpha, so MIP scales the result instead.
				if (chunkedDraw && !mip) {
					colorSample.a *= params.backOpacity;
				}
				if (colorSample.a >= 0.01) {
					if (!bgHasHit) {
						bgHasHit = true;
						firstHit = samplePos;
					}
					// Identity defaults, so the branch below is the only thing that
					// has to know about the gradient: a magnitude of 1 is a no-op in
					// the gradient-opacity pow(), and localNormal is read only under
					// silhouettePower > 0, which implies needsGradient.
					var gradMagnitude = 1.0;
					var localNormal = vec3f(0.0);
					var finalRGB = applyGamma(colorSample.rgb, params.invGamma);
					if (needsGradient) {
						let gradSample = textureSampleLevel(volumeGradient, tex_sampler, volCoord, 0.0);
						gradMagnitude = gradSample.a;
						// Guarded normalize: the precompute writes 0.5 (a zero vector
						// once decoded) wherever the data is flat, and normalize(0) is
						// NaN -- which would poison the matcap lookup and, below, the
						// silhouette dot. The guarded form leaves both defined.
						let gradVec = gradSample.rgb * 2.0 - 1.0;
						localNormal = gradVec / max(length(gradVec), 1e-6);
						let lightingAmount = localGradientAmount;
						if (lightingAmount > 0.0) {
							let n = norm3 * localNormal;
							// See layerShade() for why x is flipped, not y.
							let uv = vec2f(-n.x, n.y) * 0.5 + 0.5;
							let mc_rgb = textureSampleLevel(matcap, tex_sampler, uv, 0.0).rgb * (1.0 + (lightingAmount / 3.0));
							finalRGB *= mix(vec3f(1.0), mc_rgb, lightingAmount);
						}
					}
					// Step-size correction compensates a coarse brick's sparser
					// sampling in an OVER accumulation. A max projection reads
					// each sample independently, so correcting it would brighten
					// coarse bricks instead of matching them.
					var correctedA = select(stepCorrectAlpha(colorSample.a, max(slab * refPerLen, 1e-3) * params.lodOpacityScale), colorSample.a, mip);
					// Gradient opacity: scale alpha by the gradient magnitude raised to
					// gradientOpacity*8. This is the analytic form of the old NiiVue's
					// 192-entry LUT, which held exactly pow(i/191, opacity*8) -- so
					// there is no table to upload and 0 is a no-op by construction
					// (pow(m, 0) == 1) rather than by a special case. Homogeneous
					// interior has magnitude ~0 and fades out; edges keep their alpha.
					if (params.gradientOpacity > 0.0) {
						correctedA *= pow(gradMagnitude, params.gradientOpacity * 8.0);
					}
					// Silhouette: fade material whose surface faces the camera and keep
					// material seen edge-on, so a surface reads as a rim. The hard cull
					// above 1-silhouette is what opens the interior at higher settings.
					if (params.silhouettePower > 0.0) {
						let viewAlign = abs(dot(localNormal, dir));
						correctedA *= pow(1.0 - viewAlign, params.silhouettePower);
						if (viewAlign > 1.0 - params.silhouettePower) { correctedA = 0.0; }
					}
					if (mip) {
						// Gradient opacity and silhouette scale a MIP sample by their factor.
						colAcc = max(colAcc, mipPremultiplied(finalRGB, colorSample.a) * (correctedA / colorSample.a));
					} else {
						let premultiplied = vec4f(finalRGB * correctedA, correctedA);
						colAcc = (1.0 - colAcc.a) * premultiplied + colAcc;
						if (colAcc.a > earlyTermination) { break; }
					}
				}
				samplePos += deltaDir;
			}
			// Clip surface ambient occlusion
			if (clipSurfaceHit) {
				var min1 = 1000.0;
				var min2 = 1000.0;
				let firstHit1 = firstHit - deltaDir;
				for (var ci: i32 = 0; ci < MAX_CLIP_PLANES; ci++) {
					let d = distance2Plane(firstHit1, params.clipPlanes[ci]);
					if (d < min1) {
						min2 = min1;
						min1 = d;
					} else if (d < min2) {
						min2 = d;
					}
				}
				let thresh = 1.2 * stepSize;
				if (cutaway && min2 < thresh && sampleRange.x > 0.0) {
					if (abs(sampleRange.x - firstHit.a) > (2.0 * thresh) && abs(sampleRange.y - firstHit.a) > (2.0 * thresh)) {
						min2 = thresh;
					}
				}
				let aoFrac = 0.5;
				let factor = (1.0 - aoFrac) + aoFrac * clamp(min2 / thresh, 0.0, 1.0);
				colAcc = vec4f(colAcc.rgb * factor, colAcc.a);
			}
			if (clipSurfaceHit && params.clipPlaneColor.a < 0.0) {
				colAcc = vec4f(mix(colAcc.rgb, clipPlaneColorX.rgb, abs(params.clipPlaneColor.a)), colAcc.a);
			}
			// If fine pass produced nothing, use clip plane color as fallback
			if (colAcc.a <= 0.001 || !bgHasHit) {
				if (isClip && !chunkedDraw) {
					let clipAlpha = clipPlaneColorX.a;
					colAcc = vec4f(clipPlaneColorX.rgb * clipAlpha, clipAlpha);
				}
			} else {
				fragDepth = frac2ndc(firstHit.xyz);
			}
		}
	}
	// Scale the ACCUMULATED background once, not each sample -- see the matching
	// comment in gl/renderShader.ts. Per-sample alpha is an absorption
	// coefficient, so scaling it barely moves a ray that saturates anyway.
	// colAcc is premultiplied, so this scales colour and alpha together.
	// Single full-volume draws only -- see the matching note in gl/renderShader.ts.
	// MAX blending is linear in a scale, so a chunked MIP scales exactly too.
	if (!chunkedDraw || mip) {
		colAcc *= params.backOpacity;
	}
	// --- Optional passes. By default overlays ignore the clip plane (march the
	// full original ray); when clipPlaneOverlay is set they are clipped with the
	// base: solid clip keeps [sampleRange.x, sampleRange.y], cutaway skips it. ---
	let backNearest = clipOffset + firstHit.a;
	let depthFactor = 0.3;
	// Clip the optional passes with the base when clipPlaneOverlay is set. Gate on
	// hasClip (a clip plane is active), NOT isClip (this chunk's ray straddles the
	// plane): a chunked draw splits the volume into cubes, and a cube lying wholly
	// on the removed side has sampleRange == (0,0) with isClip == false. Using
	// isClip there left ovClipMode == 0, so the overlay rendered the full cube and
	// leaked through the clipped-away region. With hasClip the solid range maps
	// every case correctly: full-keep -> (0,len) keeps all, straddle -> partial,
	// wholly-removed -> (0,0) keeps nothing.
	let clipOverlay = params.clipPlaneOverlay > 0.5 && hasClip;
	let ovClipMode = select(0.0, select(1.0, 2.0, cutaway), clipOverlay);
	let ovClipLo = sampleRange.x;
	let ovClipHi = sampleRange.y;
	// Overlay pass. Overlays carry no precomputed gradient texture (the combined
	// overlay texture is rebuilt whenever any overlay changes, e.g. an opacity
	// drag, so a cached gradient would thrash), so lighting comes from the
	// in-shader stencil — per sample, since an overlay stack is translucent.
	if (HAS_OVERLAY && textureDimensions(overlay, 0).x > 2) {
		// Same reference density as the background: one sample per finest voxel.
		// MIP reads each sample independently, so it takes no correction.
		let ovAlphaExp = select(1.0, stepSize * refPerLen, params.overlayOpacityCorrection > 0.5 && !mip);
		let result = rayMarchPass(overlay, tex_sampler, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, earlyTermination, ovClipLo, ovClipHi, ovClipMode, params.gradientAmount, params.invGamma, ovAlphaExp, mip);
		depthAwareMix(&colAcc, result, backNearest, &fragDepth, depthFactor, mip);
	}
	// PAQD pass (raw data with GPU-side LUT lookup + easing)
	if (HAS_PAQD && textureDimensions(paqd, 0).x > 2) {
		let result = rayMarchPaqd(paqd, paqdLut, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, earlyTermination, params.paqdUniforms, ovClipLo, ovClipHi, ovClipMode, mip);
		depthAwareMix(&colAcc, result, backNearest, &fragDepth, depthFactor, mip);
	}
	// Drawing pass (nearest-neighbor sampling for ray-march, linear for gradient)
	if (HAS_DRAWING && textureDimensions(drawing, 0).x > 2) {
		var result = rayMarchPass(drawing, nearest_sampler, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, earlyTermination, ovClipLo, ovClipHi, ovClipMode, 0.0, 1.0, 1.0, mip);
		// Matcap lighting at FIRST HIT only (unlike the overlay, which shades
		// every sample): a drawing is a label mask read as an opaque surface,
		// so one shade for the whole ray is both correct and far cheaper.
		if (result.color.a > 0.001 && params.gradientAmount > 0.0) {
			let shade = layerShade(drawing, result.firstHit.xyz, params.gradientAmount);
			// result.color is premultiplied (rgb = actualColor * alpha).
			// Clamp to alpha so the shade (which can exceed 1.0 via the
			// matcap brighten) can't push rgb > alpha and break the
			// premultiplied-alpha invariant that depthAwareMix and
			// framebuffer blending assume.
			let shadedRgb = min(result.color.rgb * shade, vec3f(result.color.a));
			result.color = vec4f(shadedRgb, result.color.a);
		}
		depthAwareMix(&colAcc, result, backNearest, &fragDepth, depthFactor, mip);
	}
	// Final output
	if (colAcc.a <= 0.001) {
		discard;
	}
	var output: FragmentOutput;
	// Single full-volume draws can present an early-terminated ray as opaque.
	// Chunked draws must emit the true per-segment premultiplied alpha so the
	// back-to-front chunk blend reconstructs the full ray without over-occluding
	// deeper chunks.
	// A max projection never early-terminates, so a high alpha means "the
	// brightest sample was nearly opaque", not "the ray saturated". Promoting it
	// to fully opaque would throw away that modulation.
	if (chunkedDraw || mip) {
		output.color = colAcc;
	} else if (colAcc.a >= earlyTermination) {
		output.color = vec4f(colAcc.rgb / colAcc.a, 1.0);
	} else {
		output.color = colAcc;
	}
	// Cross-fade a streaming chunk in over the coarse floor (premultiplied, so
	// scaling the whole vec4 fades presence + coverage together). 1.0 = no-op.
	output.color = output.color * params.fadeAlpha;
	output.fragDepth = fragDepth;
	return output;
}
`,xr=32,Sr={create(e,t,n,r,i){let a=e.createTexture({size:[n,r,i],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST,dimension:`3d`});return e.queue.writeTexture({texture:a},t,{bytesPerRow:n*4,rowsPerImage:r},[n,r,i]),a},write(e,t,n,r,i,a){e.queue.writeTexture({texture:t},n,{bytesPerRow:r*4,rowsPerImage:i},[r,i,a])},writeBox(e,t,n){let[r,i]=n.size;e.queue.writeTexture({texture:t,origin:n.origin},n.bytes,{bytesPerRow:r*4,rowsPerImage:i},n.size)},destroy(e,t){t.destroy()}},X=512,Z=Math.ceil(X/256)*256,Cr=128*Z,wr=xr*L,Tr=Cr+wr*Z,Er=Cr+2*wr*Z,Dr=class extends He{constructor(e=``){super(Sr,e),this.clipSpaceZeroToOne=!0,this._limitName=`maxTextureDimension3D`,this._backendLabel=`WebGPU`,this.pipeline=null,this.pipelineChunked=null,this.pipelineChunkedMip=null,this.bindLayout=null,this.bindGroup=null,this.placeholderLut2D=null,this.sampler=null,this.samplerNearest=null,this.paramsBuffer=null,this.vertexBuffer=null,this.indexBuffer=null,this.depthFormat=`depth24plus`,this._device=null,this._bindTexVol=null,this._bindTexGrad=null,this._bindTexMatcap=null,this._variantPipelines=/* @__PURE__ */ new Map,this._pipelineDesc=null,this._bindTexOverlay=null,this._bindTexPaqd=null,this._bindTexDraw=null,this._bindTexLut=null,this._bindGroupCache=/* @__PURE__ */ new Map,this._activeVolKey=null,this._floorBindGroup=null,this._floorWholeBindGroup=null,this._retiringBindGroups=/* @__PURE__ */ new WeakMap,this._bindGroupSharedKey={matcap:null,overlay:null,paqd:null,draw:null,lut:null}}async init(e,t,n,r,i=_e,a=`depth24plus`){if(this._device=e,this.depthFormat=a,this.isReady)return;this.maxTextureDimension3D=r,this._chunkResidencyBytes=i,this.sampler=e.createSampler({magFilter:`linear`,minFilter:`linear`}),this.samplerNearest=e.createSampler({magFilter:`nearest`,minFilter:`nearest`}),this.vertexBuffer=e.createBuffer({size:this.cube.vertices.length*4,usage:GPUBufferUsage.VERTEX,mappedAtCreation:!0}),new Float32Array(this.vertexBuffer.getMappedRange()).set(this.cube.vertices),this.vertexBuffer.unmap(),this.indexBuffer=e.createBuffer({size:this.cube.indices.length*2,usage:GPUBufferUsage.INDEX,mappedAtCreation:!0}),new Uint16Array(this.indexBuffer.getMappedRange()).set(this.cube.indices),this.indexBuffer.unmap(),this.paramsBuffer=e.createBuffer({size:Z*(128+3*wr),usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this.placeholderOverlay=e.createTexture({size:[2,2,2],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST,dimension:`3d`}),this.placeholderLut2D=e.createTexture({size:[1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),this.matcapTexture=null,this.bindLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT|GPUShaderStage.VERTEX,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:X}},{binding:1,visibility:GPUShaderStage.FRAGMENT|GPUShaderStage.VERTEX,texture:{viewDimension:`3d`}},{binding:2,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`2d`}},{binding:3,visibility:GPUShaderStage.FRAGMENT,sampler:{type:`filtering`}},{binding:4,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:5,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:6,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:7,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:8,visibility:GPUShaderStage.FRAGMENT,sampler:{type:`non-filtering`}},{binding:9,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`2d`}}]});let o=e.createShaderModule({code:Tn+br}),s=e.createPipelineLayout({bindGroupLayouts:[this.bindLayout]});this._pipelineDesc=e=>({layout:s,multisample:{count:n},vertex:{module:o,entryPoint:`vertex_main`,buffers:[{arrayStride:12,attributes:[{format:`float32x3`,offset:0,shaderLocation:0}]}]},fragment:{module:o,entryPoint:`fragment_main`,constants:e,targets:[{format:t,blend:{color:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`},alpha:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`}}}]},depthStencil:{depthWriteEnabled:!0,depthCompare:`less`,format:this.depthFormat},primitive:{topology:`triangle-strip`,stripIndexFormat:`uint16`,cullMode:`back`}}),this._variantPipelines=/* @__PURE__ */ new Map,this.pipeline=e.createRenderPipeline(this._pipelineDesc({}));let c=this.bindLayout,l=r=>e.createRenderPipeline({layout:e.createPipelineLayout({bindGroupLayouts:[c]}),multisample:{count:n},vertex:{module:o,entryPoint:`vertex_main`,buffers:[{arrayStride:12,attributes:[{format:`float32x3`,offset:0,shaderLocation:0}]}]},fragment:{module:o,entryPoint:`fragment_main`,targets:[{format:t,blend:r}]},depthStencil:{depthWriteEnabled:!0,depthCompare:`always`,format:this.depthFormat},primitive:{topology:`triangle-strip`,stripIndexFormat:`uint16`,cullMode:`back`}});this.pipelineChunked=l({color:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`},alpha:{srcFactor:`one`,dstFactor:`one-minus-src-alpha`}}),this.pipelineChunkedMip=l({color:{operation:`max`,srcFactor:`one`,dstFactor:`one`},alpha:{operation:`max`,srcFactor:`one`,dstFactor:`one`}}),this.isReady=!0}_ctx(){return this._device}_deviceMax3D(e){return e.limits.maxTextureDimension3D}_deleteTexture(e,t){t?.destroy()}_orientOneShot(e,t,n,r,i,a,o=null,s=null,c=!1){return lr(e,t,n,r,i,a,o,s,c)}_orientOverlayChunked(e,t,n,r,i,a,o){return ur(e,t,n,r,i,a,o)}async _prepareOrientCache(e,t,n,r,i,a,o,s=!1){let c=await sr(e,t,n,r,i,a,o,s);return cr(e,c),c}_destroyOrientCache(e,t){ar(t)}_prepareRgbaCache(e,t,n){return Qn(e,t,n)}_destroyRgbaCache(e,t){$n(t)}_buildGradient(e,t,n){return Yt(e,t)}_buildGradientSync(e,t,n){return Jt(e,t)}_loadMatcapTex(e,t){return $t(e,t)}async _onMatcapUpdated(e){await e.queue.onSubmittedWorkDone()}_blendOverlays(e,t,n,r,i,a){return Et(e,t,n,r,i,a)}_createModTex(e,t){return q(e,t)}_uploadPaqdVolume(e,t,n){let r=e.createTexture({size:n,format:`rgba8unorm`,dimension:`3d`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return e.queue.writeTexture({texture:r},t.buffer,{bytesPerRow:n[0]*4,rowsPerImage:n[1]},n),r}_uploadPaqdChunk(e,t,n){return Sr.create(e,t,n[0],n[1],n[2])}_uploadPaqdLut(e,t){let n=e.createTexture({size:[256,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return e.queue.writeTexture({texture:n},t.buffer,{bytesPerRow:1024,rowsPerImage:1},[256,1]),n}_createChunkedEntry(e,t){return{...e,bindGroups:t.chunks.map(()=>null)}}_destroyChunk(e,t){yr([t])}_newChunkUploader(e,t,n,r,i){return vr(e,t,n,()=>this._needsGradient(t),r,i)}_resetChunkBindings(e){e.bindGroups=e.plan.chunks.map(()=>null)}_invalidateBaseChunkBinding(e){let t=this._activeChunked;t&&(t.bindGroups[e]=null)}_onChunkEvicted(e,t,n){e.bindGroups[t]=null,n?.(t)}_onStackFuseInvalidated(e){let t=this._activeChunked;t&&(t.bindGroups[e]=null)}_onFloorCleared(){this._floorBindGroup=null}_onActiveChunkedBound(e){this._activeVolKey=e||null,this.bindGroup=null}_onActiveSingleBound(e){this._activeVolKey=e}_isCurrentVolumeCacheOwned(){return this._activeVolKey!==null}_onBindCachedEntry(e,t){if(this._activeVolKey=e,t.kind===`chunked`){this.bindGroup=null;return}let n=this._bindGroupCache.get(e);n&&(this.bindGroup=n,this._bindTexVol=t.volumeTexture,this._bindTexGrad=t.volumeGradientTexture||this.placeholderOverlay)}_onSingleGradientBuilt(e){this._bindGroupCache.delete(e)}_onEvictCacheKey(e){this._bindGroupCache.delete(e)}_invalidateBindGroupCache(){this._bindGroupCache.clear(),this._floorBindGroup=null,this._floorWholeBindGroup=null,this._retiringBindGroups=/* @__PURE__ */ new WeakMap;for(let e of this._texCache.values())if(e.kind===`chunked`)for(let t=0;t<e.bindGroups.length;t++)e.bindGroups[t]=null}async maskOverlayByBackground(e){if(!this.overlayTexture||!this.volumeTexture)return;let t=await pr(e,this.volumeTexture,this.overlayTexture);this._deleteNonCachedOverlayTexture(e),this.overlayTexture=t}updateBindGroup(e){if(!this.isReady||!this.bindLayout||!this.paramsBuffer||!this.sampler||!this.samplerNearest||!this.matcapTexture||!this.placeholderOverlay||!this.placeholderLut2D)return;let t=this.overlayTexture||this.placeholderOverlay,n=this.paqdTexture||this.placeholderOverlay,r=this.drawingTexture||this.placeholderOverlay,i=this.paqdLutTexture||this.placeholderLut2D,a=this._bindGroupSharedKey;if((a.matcap!==this.matcapTexture||a.overlay!==t||a.paqd!==n||a.draw!==r||a.lut!==i)&&(this._invalidateBindGroupCache(),this._bindGroupSharedKey={matcap:this.matcapTexture,overlay:t,paqd:n,draw:r,lut:i}),this._activeChunked||!this.volumeTexture)return;let o=this.volumeGradientTexture||this.placeholderOverlay;this.bindGroup&&this._bindTexVol===this.volumeTexture&&this._bindTexGrad===o&&this._bindTexMatcap===this.matcapTexture&&this._bindTexOverlay===t&&this._bindTexPaqd===n&&this._bindTexDraw===r&&this._bindTexLut===i||(this.bindGroup=e.createBindGroup({layout:this.bindLayout,entries:[{binding:0,resource:{buffer:this.paramsBuffer,size:X}},{binding:1,resource:this.volumeTexture.createView()},{binding:2,resource:this.matcapTexture.createView()},{binding:3,resource:this.sampler},{binding:4,resource:o.createView()},{binding:5,resource:t.createView()},{binding:6,resource:n.createView()},{binding:7,resource:r.createView()},{binding:8,resource:this.samplerNearest},{binding:9,resource:i.createView()}]}),this._bindTexVol=this.volumeTexture,this._bindTexGrad=o,this._bindTexMatcap=this.matcapTexture,this._bindTexOverlay=t,this._bindTexPaqd=n,this._bindTexDraw=r,this._bindTexLut=i,this._activeVolKey&&this._bindGroupCache.set(this._activeVolKey,this.bindGroup))}draw(e,t,n,r,i,a,o,s,c,l,u,d,p=!1,m=[0,0,0,0],h=.95,g=1){if(!this.isReady||!this.pipeline||!this.paramsBuffer||!this.vertexBuffer||!this.indexBuffer)return;if(this._activeChunked){this._drawChunked(e,t,n,r,i,a,o,s,c,l,u,d,p,m,h,g);return}if(!this.bindGroup||!this.volumeTexture)return;let _=Math.trunc(n*Z);if(!Number.isFinite(_))return;this._writeRenderParams(e,this.paramsBuffer,_,r,i,a,o,s,c,l,p,m,h,u,d,f([this.volumeTexture.width,this.volumeTexture.height,this.volumeTexture.depthOrArrayLayers]),0,1,g);let v=this._bindTexOverlay!==this.placeholderOverlay||this._bindTexPaqd!==this.placeholderOverlay||this._bindTexDraw!==this.placeholderOverlay?null:this._variantPipeline(e,fe({clipPlanes:d,isClipCutaway:p,renderMode:this.renderMode,cubic:this.isCubicInterpolation&&this._cubicVolumeSafe,gradientAmount:c,gradientOpacity:this.gradientOpacity,silhouette:this.silhouette}));t.setPipeline(v??this.pipeline),t.setBindGroup(0,this.bindGroup,[_]),t.setVertexBuffer(0,this.vertexBuffer),t.setIndexBuffer(this.indexBuffer,`uint16`),t.drawIndexed(this.cube.indices.length)}_variantPipeline(e,t){let n=this._variantPipelines,r=n.get(t);return r!==void 0||!this._pipelineDesc?r??null:(n.set(t,null),e.createRenderPipelineAsync(this._pipelineDesc(De(t))).then(e=>n.set(t,e)).catch(e=>h.warn(`Render pipeline variant ${t} failed: ${e}`)),null)}_drawChunked(e,t,n,r,i,a,o,s,c,l,u,d,f,p,m,h){this._drawChunkedEntry(e,t,this._activeChunked,!1,Cr,n,r,i,a,o,s,c,l,u,d,f,p,m,h)}drawOverlayChunked(e,t,n,r,i,a,o,s,c,l,u,d,f=!1,p=[0,0,0,0],m=.95){this._activeOverlayChunked&&this._drawChunkedEntry(e,t,this._activeOverlayChunked,!0,Tr,n,r,i,a,o,s,c,l,u,d,f,p,m)}_drawChunkedEntry(e,t,n,r,i,a,o,s,l,d,f,p,m,h,g,_,v,y,b=1){if(!n||!this.pipelineChunked||!this.pipelineChunkedMip||!this.paramsBuffer||!this.vertexBuffer||!this.indexBuffer||!this.bindLayout||!this.sampler||!this.samplerNearest||!this.matcapTexture||!this.placeholderOverlay||!this.placeholderLut2D||n.manager.chunkCount===0||a<0||a>=xr)return;let x=this.paqdLutTexture||this.placeholderLut2D,S=r?this.placeholderOverlay:this.overlayTexture||this.placeholderOverlay,C=r?this.placeholderOverlay:this.paqdTexture||this.placeholderOverlay,w=r?this.placeholderOverlay:this.drawingTexture||this.placeholderOverlay,{floorOnly:T,floorActive:E,explode:ee,brickOpacity:te,order:ne,drawingChunks:D,overlayChunks:O,paqdChunks:k,stackFuse:A,stackRegions:re,stackGen:ie,combinedOverlay:M}=this._prepareChunkDraw(n,r,f,d,!0);t.setPipeline(this.renderMode===j.MAXIMUM?this.pipelineChunkedMip:this.pipelineChunked),t.setVertexBuffer(0,this.vertexBuffer),t.setIndexBuffer(this.indexBuffer,`uint16`);let N=this.paramsBuffer,P=this.matcapTexture,F=this.placeholderOverlay,I=this.bindLayout,ae=this.sampler,oe=this.samplerNearest,se=(e,t)=>[{binding:0,resource:{buffer:N,size:X}},{binding:1,resource:e.createView()},{binding:2,resource:P.createView()},{binding:3,resource:ae},{binding:4,resource:(this.coarseFloorGradientTexture??e).createView()},...t.map((e,t)=>({binding:5+t,resource:e.createView()})),{binding:8,resource:oe},{binding:9,resource:x.createView()}],ce=(r,i)=>{let c=this.coarseFloorTexture;if(!c)return;this._floorBindGroup??=e.createBindGroup({layout:I,entries:se(c,[F,F,F])});let u=r<0,x=this._floorBindGroup;if(u){let t=[c,this.coarseFloorGradientTexture,O||A||M?F:S,k?F:C,D?F:w],n=this._floorWholeBindGroup;(!n||n.key.some((e,n)=>e!==t[n]))&&(n={key:t,group:e.createBindGroup({layout:I,entries:se(c,t.slice(2))})},this._floorWholeBindGroup=n),x=n.group}let T=Er+(a*L+i)*Z;this._writeRenderParams(e,N,T,o,s,u?l:ue(n.plan,r,l,ee),d,f,p,m,_,v,y,h,g,this._floorCubeUniforms(n,r),0,te?.[r]??1,b),t.setBindGroup(0,x,[T]),t.drawIndexed(this.cube.indices.length)},le=(S,C)=>{let w=S.chunk,T=this._retiringBindGroups.get(w);T||(T=e.createBindGroup({layout:I,entries:[{binding:0,resource:{buffer:N,size:X}},{binding:1,resource:w.volumeTexture.createView()},{binding:2,resource:P.createView()},{binding:3,resource:ae},{binding:4,resource:w.volumeGradientTexture.createView()},{binding:5,resource:F.createView()},{binding:6,resource:F.createView()},{binding:7,resource:F.createView()},{binding:8,resource:oe},{binding:9,resource:x.createView()}]}),this._retiringBindGroups.set(w,T));let E=i+(a*L+C)*Z;this._writeRenderParams(e,N,E,o,s,ue(S.plan,S.index,l,null),d,f,p,m,_,v,y,h,g,{...c(S.plan,S.index),cubicSafe:n.cubicSafe&&u(S.plan)},+!!r,1,b),t.setBindGroup(0,T,[E]),t.drawIndexed(this.cube.indices.length)};if(T)ce(-1,0);else for(let u=0;u<ne.length;u++){let T=ne[u];if(T.retiring){le(T.retiring,u);continue}let j=T.index,N=n.manager.getChunk(j);if(!N){E&&ce(j,u);continue}let P=E?n.manager.fadeFraction(j,this._frameNow,this.chunkFadeMs):1;P<1&&(ce(j,u),this._fadeActive=!0);let F=n.bindGroups[j];F||(F=e.createBindGroup({layout:this.bindLayout,entries:[{binding:0,resource:{buffer:this.paramsBuffer,size:X}},{binding:1,resource:N.volumeTexture.createView()},{binding:2,resource:this.matcapTexture.createView()},{binding:3,resource:this.sampler},{binding:4,resource:N.volumeGradientTexture.createView()},{binding:5,resource:(A?A.get(j,re[j],ie)??this.placeholderOverlay:M?M.manager.getChunk(j)?.volumeTexture??this.placeholderOverlay:O?O[j]:S).createView()},{binding:6,resource:(k?k[j]:C).createView()},{binding:7,resource:(D?D[j]:w).createView()},{binding:8,resource:this.samplerNearest},{binding:9,resource:x.createView()}]}),n.bindGroups[j]=F);let I=i+(a*L+u)*Z;this._writeRenderParams(e,this.paramsBuffer,I,o,s,ue(n.plan,j,l,ee),d,f,p,m,_,v,y,h,g,{...c(n.plan,j),cubicSafe:n.cubicSafe},+!!r,P*(te?.[j]??1),b),t.setBindGroup(0,F,[I]),t.drawIndexed(this.cube.indices.length)}}_writeRenderParams(e,t,n,r,i,o,s,c,l,u,d,f,p,m,h,g,_=0,v=1,y=1){e.queue.writeBuffer(t,n,new Float32Array([...r,...i,...o,...s,1,...c,1,l,u,+!!d,_,...m,...h,...f,p,+!!this.clipPlaneOverlay,v,this.renderMode,this.isCubicInterpolation&&this._cubicVolumeSafe&&g.cubicSafe!==!1?1:0,st(this.gamma)*a(g.lodDownsample??1,this.renderMode===j.SLICES?0:this.lodBrightnessCompensation),se(g.lodDownsample??1,this.lodOpacityCompensation)*Math.max(this.opacityCorrection,1e-6),y,...g.volumeDims,1,...g.subOrigin,this.sliceFrac[0],...g.subSize,this.sliceFrac[1],...g.dataOrigin,this.sliceFrac[2],...g.dataSize,+!!this.isAlphaClipDark,...g.rayStepTexVox,this.sampleRate,this.layerGradientMode,this.gradientOpacity,this.silhouette,+!!this.isOverlayOpacityCorrected]))}destroy(){this._device&&this._destroyBaseResources(this._device),this._bindGroupCache.clear(),this._activeVolKey=null,this._floorWholeBindGroup=null,this._retiringBindGroups=/* @__PURE__ */ new WeakMap,this.placeholderLut2D&&=(this.placeholderLut2D.destroy(),null),this.paramsBuffer&&=(this.paramsBuffer.destroy(),null),this.vertexBuffer&&=(this.vertexBuffer.destroy(),null),this.indexBuffer&&=(this.indexBuffer.destroy(),null),this.bindGroup=null,this.sampler=null,this.samplerNearest=null,this.pipeline=null,this.pipelineChunked=null,this.pipelineChunkedMip=null,this._variantPipelines=/* @__PURE__ */ new Map,this._pipelineDesc=null,this.bindLayout=null,this._bindTexVol=null,this._bindTexGrad=null,this._bindTexMatcap=null,this._bindTexOverlay=null,this._bindTexPaqd=null,this._bindTexDraw=null,this._bindTexLut=null,this.isReady=!1,this._device&&=(mr(this._device),null)}},Or=class{constructor(){this.texture=null}handle(e,t,n,r,i,a,o){let s=null,c={backend:`webgpu`,device:e,pass:n,colorFormat:i,sampleCount:a,depthFormat:o,captureScene:()=>s||(c.pass.end(),s=this.copyOf(e,t,r),c.pass=t.beginRenderPass({colorAttachments:[{view:r.createView(),loadOp:`load`,storeOp:`store`}]}),c.sampleCount=1,c.depthFormat=void 0,s)};return c}copyOf(e,t,n){let r=this.texture;return r&&r.width===n.width&&r.height===n.height&&r.format===n.format||(r?.destroy(),r=e.createTexture({size:[n.width,n.height],format:n.format,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),this.texture=r),t.copyTextureToTexture({texture:n},{texture:r},[n.width,n.height]),r}destroy(){this.texture?.destroy(),this.texture=null}},kr=`struct SliceUniforms {
    mvpMtx: mat4x4f,
    frac2mm: mat4x4f,
    opacity: f32,
    overlayAlphaShader: f32,
    slice: f32,
    overlayOpacity: f32,          // opacity of overlay volume (0-1)
    axCorSag: i32,
    isAlphaClipDark: i32,
    numVolumes: f32,              // number of loaded volumes (1 = no overlay, 2+ = has overlay)
    drawRimOpacity: f32,          // <0 = disabled, >=0 = edge voxels use this alpha
    numPaqd: f32,                 // >0 = PAQD overlay loaded
    isV1SliceShader: i32,         // >0 = render fiber lines from RGBA overlay direction
    overlayOutlineWidth: f32,     // >0 = draw black outline at overlay threshold boundary
    isColormapAlphaOn2D: i32,     // >0 = background's baked colormap alpha scales slice opacity
    paqdUniforms: vec4f,          // easing parameters: [t0, t1, y1, y2]
    // Chunked-volume sampling transform. Identity for non-chunked volumes
    // (chunkSubOrigin 0, chunkSubSize 1, chunkDataOrigin 0, chunkDataSize 1).
    chunkSubOrigin: vec3f,
    // Display-gamma exponent for intensity-derived colour, in chunkSubOrigin's
    // trailing pad lane (byte 204 / float 51) so no later vec3f offset moves.
    // The reciprocal of scene.gamma, times this chunk's per-level brightness
    // compensation. 1 = exact no-op.
    invGamma: f32,
    chunkSubSize: vec3f,
    // >0 = a channel stack: its fused channels draw on opaque black, in
    // chunkSubSize's trailing pad lane (float 55).
    isChannelStack: i32,
    chunkDataOrigin: vec3f,
    drawRimWidth: f32,            // rim probe distance in pixels, chunkDataOrigin's pad lane (float 59)
    chunkDataSize: vec3f,
    volumeTexDimsFull: vec3f,     // full volume voxel dims (texture-size-independent)
    fadeAlpha: f32,               // streaming cross-fade weight [0,1]; 1 = fully present
};

@group(0) @binding(0) var<uniform> u: SliceUniforms;
@group(0) @binding(1) var volume: texture_3d<f32>;
@group(0) @binding(2) var overlay: texture_3d<f32>;
@group(0) @binding(3) var texSampler: sampler;
@group(0) @binding(4) var drawing: texture_3d<f32>;
@group(0) @binding(5) var paqdTex: texture_3d<f32>;
@group(0) @binding(6) var paqdLutTex: texture_2d<f32>;
@group(0) @binding(7) var paqdSampler: sampler;  // always linear, for smooth PAQD probabilities
@group(0) @binding(8) var overlaySampler: sampler;  // the overlay's 2D filter, independent of the background's

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) texPos: vec3f,
};

@vertex
fn vertex_main(@builtin(vertex_index) vIdx: u32) -> VertexOutput {
    // Define quad vertices: 0, 1, 2, 3 -> (0,0), (1,0), (0,1), (1,1) in triangle strip order
    var pos = vec2f(0.0);
    if (vIdx == 1u) { pos.x = 1.0; }
    else if (vIdx == 2u) { pos.y = 1.0; }
    else if (vIdx == 3u) { pos.x = 1.0; pos.y = 1.0; }

    // pos.xy in [0,1] map into this chunk's in-plane data sub-region of the
    // full-volume [0,1] cube; the depth axis stays at u.slice. Non-chunked
    // volumes pass chunkSubOrigin 0 / chunkSubSize 1 (identity mapping).
    var texPos: vec3f;
    if (u.axCorSag > 1) {
        // Sagittal: depth = X, in-plane = (Y, Z)
        texPos = vec3f(
            u.slice,
            u.chunkSubOrigin.y + pos.x * u.chunkSubSize.y,
            u.chunkSubOrigin.z + pos.y * u.chunkSubSize.z);
    } else if (u.axCorSag > 0) {
        // Coronal: depth = Y, in-plane = (X, Z)
        texPos = vec3f(
            u.chunkSubOrigin.x + pos.x * u.chunkSubSize.x,
            u.slice,
            u.chunkSubOrigin.z + pos.y * u.chunkSubSize.z);
    } else {
        // Axial: depth = Z, in-plane = (X, Y)
        texPos = vec3f(
            u.chunkSubOrigin.x + pos.x * u.chunkSubSize.x,
            u.chunkSubOrigin.y + pos.y * u.chunkSubSize.y,
            u.slice);
    }

    // Transform from fractional to mm space, then apply MVP
    let mm = u.frac2mm * vec4f(texPos, 1.0);

    var out: VertexOutput;
    out.position = u.mvpMtx * mm;
    out.texPos = texPos;
    return out;
}

// Overlay alpha of the voxel holding pos. The outline classifies whole voxels:
// interpolated alpha reaches 1.0 only between supra-threshold voxel centres,
// which is a zero-width line for a cluster one voxel wide.
fn overlayVoxelAlpha(pos: vec3f) -> f32 {
    let dims = vec3i(textureDimensions(overlay, 0));
    return textureLoad(overlay, clamp(vec3i(pos * vec3f(dims)), vec3i(0), dims - 1), 0).a;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
    // Past the volume edge (mosaic tile): draw nothing, not the clamped edge slice.
    let vox = in.texPos * u.volumeTexDimsFull;
    if (any(vox < vec3f(-0.01)) || any(vox > u.volumeTexDimsFull + 0.01)) {
        discard;
    }
    // Map the full-volume texPos into this chunk's local texture (skips the
    // halo). Identity for non-chunked volumes.
    let volPos = (in.texPos - u.chunkSubOrigin) / u.chunkSubSize
        * u.chunkDataSize + u.chunkDataOrigin;
    // Sample background volume (use textureSampleLevel to avoid uniform control flow issues)
    let background = textureSampleLevel(volume, texSampler, volPos, 0.0);
    var color = vec4f(applyGamma(background.rgb, u.invGamma), u.opacity);

    // Opt-in: scale by the colormap alpha the orient prepass baked, so a
    // palette that carries its structure in alpha reads the same in 2D as it
    // does in the 3D ray-march (which always samples this alpha). Off by
    // default, since most colormaps ramp alpha and would gain a 2D fade.
    if (u.isColormapAlphaOn2D != 0) {
        color.a *= background.a;
    }

    // Handle alpha clipping for dark values (FSLeyes style)
    if (u.isAlphaClipDark != 0 && background.a == 0.0) {
        color.a = 0.0;
    }

    // Apply overlay alpha modulation
    color.a *= u.overlayAlphaShader;

    // A channel stack draws opaque, on black, as fluorescence viewers do: its
    // volumes[0] is one of the channels fused into the overlay texture, so
    // the canvas background must not show through.
    if (u.isChannelStack != 0) {
        color = vec4f(0.0, 0.0, 0.0, 1.0);
    }

    // Overlay blending (only when overlay volumes are loaded)
    if (u.numVolumes > 1.0) {
        {
            var ocolor = textureSampleLevel(overlay, overlaySampler, volPos, 0.0);
            ocolor.a *= u.overlayOpacity;
            // V1 fiber line visualization: render colored line along fiber direction within each voxel
            if (u.isV1SliceShader != 0 && ocolor.a > 0.0) {
                // Decode sign polarity from alpha's 3 least-significant bits
                let alpha = u32(ocolor.a * 255.0);
                var xyzFlip = vec3f(f32((alpha & 1u) > 0u), f32((alpha & 2u) > 0u), f32((alpha & 4u) > 0u));
                xyzFlip = xyzFlip * 2.0 - 1.0;
                let v1dir = normalize(ocolor.rgb * xyzFlip);
                var vxl = fract(vox) - 0.5;
                vxl.x = -vxl.x;
                var t = dot(vxl, v1dir);
                var P = t * v1dir;
                let dx = length(P - vxl);
                ocolor.a = (1.0 - smoothstep(0.2, 0.25, dx)) * length(ocolor.rgb);
                ocolor = vec4f(normalize(ocolor.rgb), ocolor.a);
                // Depth shading: compare distance half a voxel closer to viewer
                let pan = 0.5;
                if (u.axCorSag == 0) { vxl.z -= pan; }
                if (u.axCorSag == 1) { vxl.y -= pan; }
                if (u.axCorSag == 2) { vxl.x += pan; }
                t = dot(vxl, v1dir);
                P = t * v1dir;
                let dx2 = length(P - vxl);
                ocolor = vec4f(ocolor.rgb + vec3f(dx2 - dx - 0.5 * pan), ocolor.a);
            } else {
                // Gamma the colormapped overlay like the background. Skipped in
                // the V1 branch above, where rgb is a normalized fiber
                // DIRECTION, not a colour — a pow() there would bend the
                // encoded vector.
                ocolor = vec4f(applyGamma(ocolor.rgb, u.invGamma), ocolor.a);
            }
            // Overlay outline: a black border just outside the supra-threshold
            // voxels, so the outline never covers them
            if (u.overlayOutlineWidth > 0.0) {
                let vx = u.overlayOutlineWidth / vec3f(textureDimensions(overlay, 0));
                let vxR = vec3f(volPos.x + vx.x, volPos.y, volPos.z);
                let vxL = vec3f(volPos.x - vx.x, volPos.y, volPos.z);
                let vxA = vec3f(volPos.x, volPos.y + vx.y, volPos.z);
                let vxP = vec3f(volPos.x, volPos.y - vx.y, volPos.z);
                let vxS = vec3f(volPos.x, volPos.y, volPos.z + vx.z);
                let vxI = vec3f(volPos.x, volPos.y, volPos.z - vx.z);
                if (overlayVoxelAlpha(volPos) < 1.0) {
                    // Sub-threshold voxel: check if any in-plane neighbor is supra-threshold
                    var na = 0.0;
                    if (u.axCorSag != 2) { na = max(na, overlayVoxelAlpha(vxR)); na = max(na, overlayVoxelAlpha(vxL)); }
                    if (u.axCorSag != 1) { na = max(na, overlayVoxelAlpha(vxA)); na = max(na, overlayVoxelAlpha(vxP)); }
                    if (u.axCorSag != 0) { na = max(na, overlayVoxelAlpha(vxS)); na = max(na, overlayVoxelAlpha(vxI)); }
                    // In-plane diagonal corners
                    if (u.axCorSag == 0) { na = max(na, overlayVoxelAlpha(vec3f(volPos.x + vx.x, volPos.y + vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x - vx.x, volPos.y + vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x + vx.x, volPos.y - vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x - vx.x, volPos.y - vx.y, volPos.z))); }
                    if (u.axCorSag == 1) { na = max(na, overlayVoxelAlpha(vec3f(volPos.x + vx.x, volPos.y, volPos.z + vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x - vx.x, volPos.y, volPos.z + vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x + vx.x, volPos.y, volPos.z - vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x - vx.x, volPos.y, volPos.z - vx.z))); }
                    if (u.axCorSag == 2) { na = max(na, overlayVoxelAlpha(vec3f(volPos.x, volPos.y + vx.y, volPos.z + vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x, volPos.y - vx.y, volPos.z + vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x, volPos.y + vx.y, volPos.z - vx.z))); na = max(na, overlayVoxelAlpha(vec3f(volPos.x, volPos.y - vx.y, volPos.z - vx.z))); }
                    if (na >= 1.0) { ocolor = vec4f(0.0, 0.0, 0.0, 1.0); }
                }
            }
            let a = color.a + ocolor.a * (1.0 - color.a);
            if (a > 0.0) {
                color = vec4f(mix(color.rgb, ocolor.rgb, ocolor.a / a), a);
            }
        }
    }

    // PAQD blending (raw data with GPU-side LUT lookup + easing)
    // Label indices use nearest-neighbor (textureLoad); probabilities use linear
    // interpolation (textureSampleLevel) for smooth distance-field boundaries.
    if (u.numPaqd > 0.0) {
        let pDims = vec3i(textureDimensions(paqdTex, 0));
        if (pDims.x > 2) {
            // Nearest: label indices (R,G) — interpolating discrete indices is meaningless.
            // Sampled through volPos so a chunked PAQD layer reads its per-chunk
            // texture (volPos is the identity transform for non-chunked volumes).
            let pCoord = clamp(vec3i(volPos * vec3f(pDims)), vec3i(0), pDims - 1);
            let raw = textureLoad(paqdTex, pCoord, 0);
            // Linear: probabilities (B,A) — smooth distance-field-like alpha
            let smoothProb = textureSampleLevel(paqdTex, paqdSampler, volPos, 0.0);
            let prob1 = smoothProb.b;
            let prob2 = smoothProb.a;
            let total = prob1 + prob2;
            if (total > 0.004) {
                let idx1 = i32(round(raw.r * 255.0));
                let idx2 = i32(round(raw.g * 255.0));
                let c1 = textureLoad(paqdLutTex, vec2i(clamp(idx1, 0, 255), 0), 0);
                let c2 = textureLoad(paqdLutTex, vec2i(clamp(idx2, 0, 255), 0), 0);
                let w = prob2 / total;
                let prgb = mix(c1.rgb, c2.rgb, w);
                let palpha = paqdEaseAlpha(prob1, u.paqdUniforms);
                if (palpha > 0.0) {
                    // Always blend PAQD in front for 2D slices (background is typically opaque)
                    let a = palpha + color.a * (1.0 - palpha);
                    color = vec4f(mix(color.rgb, prgb, palpha / max(a, 0.001)), a);
                }
            }
        }
    }

    // Discard fully transparent pixels so they don't write to the depth buffer
    // (allows meshes behind transparent slice areas to show through)
    if (color.a <= 0.0) {
        discard;
    }

    // Drawing overlay (nearest-neighbor via textureLoad) — always runs.
    // Sampled through volPos so a chunked drawing layer reads its per-chunk
    // texture (volPos is the identity transform for non-chunked volumes).
    // dpdx/dpdy must be in uniform control flow, so compute before branching
    // Probing one point drawRimWidth pixels out keeps the rim at 4 taps; a
    // region thinner than the width can be stepped over (no rim there).
    let drawOffsetX = dpdx(volPos) * u.drawRimWidth;
    let drawOffsetY = dpdy(volPos) * u.drawRimWidth;
    let drawDims = vec3i(textureDimensions(drawing, 0));
    let drawCoord = vec3i(volPos * vec3f(drawDims));
    let drawColor = textureLoad(drawing, clamp(drawCoord, vec3i(0), drawDims - 1), 0);
    if (drawColor.a > 0.0) {
        var da = drawColor.a;
        if (u.drawRimOpacity >= 0.0) {
            let L = textureLoad(drawing, clamp(vec3i((volPos - drawOffsetX) * vec3f(drawDims)), vec3i(0), drawDims - 1), 0);
            let R = textureLoad(drawing, clamp(vec3i((volPos + drawOffsetX) * vec3f(drawDims)), vec3i(0), drawDims - 1), 0);
            let T = textureLoad(drawing, clamp(vec3i((volPos - drawOffsetY) * vec3f(drawDims)), vec3i(0), drawDims - 1), 0);
            let B = textureLoad(drawing, clamp(vec3i((volPos + drawOffsetY) * vec3f(drawDims)), vec3i(0), drawDims - 1), 0);
            if (any(L.rgb != drawColor.rgb) || any(R.rgb != drawColor.rgb) ||
                any(T.rgb != drawColor.rgb) || any(B.rgb != drawColor.rgb)) {
                da = u.drawRimOpacity;
            }
        }
        color = vec4f(mix(color.rgb, drawColor.rgb, da), max(color.a, drawColor.a));
    }
    // Cross-fade a streaming fine chunk in over the coarse floor: scale only the
    // alpha (straight-alpha blend), so the floor behind shows through until the
    // chunk has fully faded in. 1.0 = no-op (floor draws + settled chunks).
    color.a = color.a * u.fadeAlpha;
    return color;
}
`,Ar=256,jr=272,Mr=Math.ceil(jr/Ar)*Ar,Nr=128,Pr=32,Fr=class extends T{constructor(){super(),this.pipelineFloor=null,this._drawingStore=null,this.gamma=O.gamma,this.lodBrightnessCompensation=x.lodBrightnessCompensation,this._bindTexVol=null,this._bindTexOverlay=null,this._bindTexDraw=null,this._bindTexPaqd=null,this._bindTexLut=null,this._chunkBindGroups=/* @__PURE__ */ new Map,this.pipeline=null,this.bindLayout=null,this.paramsBuffer=null,this.placeholderOverlay=null,this.placeholderDrawing=null,this.placeholderPaqd=null,this.placeholderLut2D=null,this.samplerLinear=null,this.samplerNearest=null,this.bindGroups=null}async init(e,t,n){if(this.isReady)return;this.paramsBuffer=e.createBuffer({size:Mr*(Nr+Pr*L),usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this.samplerLinear=e.createSampler({magFilter:`linear`,minFilter:`linear`}),this.samplerNearest=e.createSampler({magFilter:`nearest`,minFilter:`nearest`}),this.placeholderOverlay=e.createTexture({size:[2,2,2],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST,dimension:`3d`}),this.placeholderDrawing=e.createTexture({size:[2,2,2],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST,dimension:`3d`}),this.placeholderPaqd=e.createTexture({size:[2,2,2],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST,dimension:`3d`}),this.placeholderLut2D=e.createTexture({size:[1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),this.bindLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:jr}},{binding:1,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:2,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:3,visibility:GPUShaderStage.FRAGMENT,sampler:{type:`filtering`}},{binding:4,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:5,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:6,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`2d`}},{binding:7,visibility:GPUShaderStage.FRAGMENT,sampler:{type:`filtering`}},{binding:8,visibility:GPUShaderStage.FRAGMENT,sampler:{type:`filtering`}}]});let r=H(e,{module:e.createShaderModule({code:`${wn}\n${Cn}\n${kr}`}),bindGroupLayouts:[this.bindLayout],format:t,msaaCount:n,depthStencil:{depthWriteEnabled:!0,depthCompare:`less`,format:`depth24plus`}});this.pipeline=e.createRenderPipeline(r),this.pipelineFloor=e.createRenderPipeline({...r,depthStencil:{depthWriteEnabled:!1,depthCompare:`less`,format:`depth24plus`}}),this.isReady=!0}getPlaceholderOverlay(){return this.placeholderOverlay}updateBindGroup(e,t,n,r=null,i=null){if(!this.isReady||!t||!this.bindLayout||!this.paramsBuffer||!this.samplerLinear||!this.samplerNearest)return;let a=n||this.placeholderOverlay;if(!a)return;let o=this._drawingStore?.texture||this.placeholderDrawing;if(!o)return;let s=r||this.placeholderPaqd,c=i||this.placeholderLut2D;if(!s||!c||this.bindGroups&&this._bindTexVol===t&&this._bindTexOverlay===a&&this._bindTexDraw===o&&this._bindTexPaqd===s&&this._bindTexLut===c)return;this._chunkBindGroups.clear();let l=t.createView(),u=a.createView(),d=o.createView(),f=s.createView(),p=c.createView();this.bindGroups=this._samplerVariants(e,l,u,d,f,p),this._bindTexVol=t,this._bindTexOverlay=a,this._bindTexDraw=o,this._bindTexPaqd=s,this._bindTexLut=c}_chunkBindGroupFor(e,t,n,r,i,a){let o=i??this._bindTexOverlay,s=r??this._bindTexDraw,c=a??this._bindTexPaqd,l=this._bindTexLut;if(!o||!s||!c||!l)return null;let u=this._chunkBindGroups.get(t);if(u&&(u.overlay!==o||u.draw!==s||u.paqd!==c)&&(u=void 0),!u){let n=this._samplerVariants(e,t.createView(),o.createView(),s.createView(),c.createView(),l.createView());if(!n)return null;u={groups:n,overlay:o,draw:s,paqd:c},this._chunkBindGroups.set(t,u)}return u.groups[Ir(n)]}_samplerVariants(e,t,n,r,i,a){let{bindLayout:o,paramsBuffer:s,samplerLinear:c,samplerNearest:l}=this;return!o||!s||!c||!l?null:[0,1,2,3].map(u=>e.createBindGroup({layout:o,entries:[{binding:0,resource:{buffer:s,size:jr}},{binding:1,resource:t},{binding:2,resource:n},{binding:3,resource:u&1?l:c},{binding:4,resource:r},{binding:5,resource:i},{binding:6,resource:a},{binding:7,resource:c},{binding:8,resource:u&2?l:c}]}))}setDrawingStore(e){this._drawingStore=e}invalidateDrawingBindGroups(){this._chunkBindGroups.clear()}draw(e,t,n,r,i,o,s,c=0,l=1,u={background:!1,overlay:!1},d=1,p=0,m=[0,0,0,0],h=!1,g){if(!this.isReady||!this.paramsBuffer||!this.pipeline||!n.frac2mm||g&&!g.useBaseSlot&&c>=Pr)return;let _=this._drawingStore?.chunks??null,v=g&&_?_[g.chunkIndex]:void 0,y=g?this._chunkBindGroupFor(e,g.volumeTexture,u,v,g.overlayTexture,g.paqdTexture):this.bindGroups?.[Ir(u)]??null;if(!y)return;let b=g&&!g.useBaseSlot?Nr*Mr+(c*L+g.slot)*Mr:c*Mr,x=g?.transform??f(n.dimsRAS?[n.dimsRAS[1],n.dimsRAS[2],n.dimsRAS[3]]:[1,1,1]),S=new Float32Array(jr/4);S.set(i,0),S.set(n.frac2mm,16),S[32]=r.isChannelStack?0:qe(n),S[33]=r.overlayAlphaShader??1,S[34]=s,S[35]=d,S[38]=l,S[39]=r.drawRimOpacity??-1,S[40]=p,S[44]=m[0],S[45]=m[1],S[46]=m[2],S[47]=m[3];let C=new Int32Array(S.buffer);C[36]=o,C[37]=+!!r.isAlphaClipDark,C[41]=+!!h,S[42]=r.overlayOutlineWidth??0,C[43]=+!!r.isColormapAlphaOn2D,S[51]=st(this.gamma)*a(x.lodDownsample,this.lodBrightnessCompensation),S[48]=x.subOrigin[0],S[49]=x.subOrigin[1],S[50]=x.subOrigin[2],S[52]=x.subSize[0],S[53]=x.subSize[1],S[54]=x.subSize[2],C[55]=+!!r.isChannelStack,S[56]=x.dataOrigin[0],S[57]=x.dataOrigin[1],S[58]=x.dataOrigin[2],S[59]=r.drawRimWidth??1,S[60]=x.dataSize[0],S[61]=x.dataSize[1],S[62]=x.dataSize[2],S[64]=x.volumeDims[0],S[65]=x.volumeDims[1],S[66]=x.volumeDims[2],S[67]=g?.fadeAlpha??1,e.queue.writeBuffer(this.paramsBuffer,b,S),t.setPipeline(g?.useBaseSlot&&this.pipelineFloor?this.pipelineFloor:this.pipeline),t.setBindGroup(0,y,[b]),t.draw(4)}destroy(){this.placeholderOverlay&&=(this.placeholderOverlay.destroy(),null),this.placeholderDrawing&&=(this.placeholderDrawing.destroy(),null),this.placeholderPaqd&&=(this.placeholderPaqd.destroy(),null),this.placeholderLut2D&&=(this.placeholderLut2D.destroy(),null),this._drawingStore=null,this.paramsBuffer&&=(this.paramsBuffer.destroy(),null),this.bindGroups=null,this._chunkBindGroups.clear(),this.samplerLinear=null,this.samplerNearest=null,this.pipeline=null,this.bindLayout=null,this._bindTexVol=null,this._bindTexOverlay=null,this._bindTexDraw=null,this._bindTexPaqd=null,this._bindTexLut=null,this.isReady=!1}};function Ir(e){return+!!e.background+(e.overlay?2:0)}function Lr(e){return e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT,texture:{viewDimension:`3d`}},{binding:1,visibility:GPUShaderStage.FRAGMENT,sampler:{}}]})}var Rr=class{constructor(e,t,n){this.device=e,this.layout=t,this.sampler=n,this._cache=new de}group(e){return this._cache.getOrCreate(e,e=>{let t=e.size,n=this.device.createTexture({size:[t,t,t],dimension:`3d`,format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return this.device.queue.writeTexture({texture:n},e.data,{bytesPerRow:t*4,rowsPerImage:t},[t,t,t]),{texture:n,group:this.device.createBindGroup({layout:this.layout,entries:[{binding:0,resource:n.createView({dimension:`3d`})},{binding:1,resource:this.sampler}]})}}).group}clear(){this._cache.clear(({texture:e})=>e.destroy())}},zr={u8:`uint`,u16:`uint`,i16:`sint`,f32:`float`},Br={u8:[`r8uint`,1],u16:[`r16uint`,2],i16:[`r16sint`,2],f32:[`r32float`,4]},Vr=e=>`
struct Params {
  // fuseUniforms, all times scale: calMin head, width, LUT row, invert
  window: vec4f,
  calMinRest: f32,
  scale: f32,
};
@group(0) @binding(0) var<uniform> p: Params;
@group(0) @binding(1) var lut: texture_2d<f32>;
@group(1) @binding(0) var raw: texture_2d<${e===`uint`?`u32`:e===`sint`?`i32`:`f32`}>;

@vertex
fn vertex_main(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
  // One triangle over the viewport.
  return vec4f(f32((i & 1u) << 2u) - 1.0, f32((i & 2u) << 1u) - 1.0, 0.0, 1.0);
}

@fragment
fn fragment_main(@builtin(position) pos: vec4f) -> @location(0) vec4f {
  let v = f32(textureLoad(raw, vec2i(pos.xy) - 1, 0).r);
  // max() keeps the compiler from folding the two uniforms into one float32 calMin.
  // Scaled as the uniforms (fuseUniforms); a sample far outside the window
  // may reach +-Infinity, which still lands on level 255 or 0.
  let d = max(v * p.scale - p.window.x, -3.4e38) - p.calMinRest;
  let n = d * 255.0;
  let w = p.window.y;
  // Math.round(n / w): floor(x + 0.5), then undo a division rounded across a tie.
  var g = floor(n / w + 0.5);
  if ((g - 0.5) * w > n) {
    g -= 1.0;
  } else if ((g + 0.5) * w <= n) {
    g += 1.0;
  }
  // NaN fails the test: level 0, as fuseSamples (clamp(NaN) is undefined).
  g = select(0.0, min(g, 255.0), n > 0.0);
  if (p.window.w > 0.5) {
    g = 255.0 - g;
  }
  return vec4f(textureLoad(lut, vec2i(i32(g), i32(p.window.z)), 0).rgb, 1.0);
}
`,Hr=e=>`
struct Label {
  // labelUniforms: selected ID, scale of the others in 256ths, table size, table width
  selected: u32,
  other: u32,
  size: u32,
  width: u32,
};
@group(0) @binding(0) var<uniform> p: Label;
@group(1) @binding(0) var raw: texture_2d<${e===`uint`?`u32`:e===`sint`?`i32`:`f32`}>;
@group(2) @binding(0) var table: texture_2d<u32>;

@vertex
fn vertex_main(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
  return vec4f(f32((i & 1u) << 2u) - 1.0, f32((i & 2u) << 1u) - 1.0, 0.0, 1.0);
}

fn labelColor(x: u32) -> vec3u {
  var h = x;
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;
  return 64u + (((vec3u(h, h >> 8u, h >> 16u) & vec3u(255u)) * 3u) >> vec3u(2u));
}

@fragment
fn fragment_main(@builtin(position) pos: vec4f) -> @location(0) vec4f {
  let v = f32(textureLoad(raw, vec2i(pos.xy) - 1, 0).r);
  // NaN and negatives are 0, as labelId.
  let id = select(0u, u32(v), v > 0.0);
  var c: vec3u;
  if (id < p.size) {
    c = textureLoad(table, vec2u(id % p.width, id / p.width), 0).rgb;
  } else {
    c = labelColor(id);
  }
  c = (c * select(p.other, 256u, id == p.selected)) >> vec3u(8u);
  return vec4f(vec3f(c) / 255.0, 1.0);
}
`,Ur=class extends oe{constructor(...e){super(...e),this.device=null,this._layout=null,this._rawLayouts=/* @__PURE__ */ new Map,this._pipelines=/* @__PURE__ */ new Map,this._tableLayout=null,this._uniform=null,this._group=null}_destroyRaw(e){e.texture.destroy()}_destroyTable(e){e.texture.destroy()}_maxTexture(){return this.device.limits.maxTextureDimension2D}_flushJobs(e){let t=this.device,n=1;for(let t of e)n=Math.max(n,t.plan.layers.length+t.plan.labels.length);let r=t.limits.minUniformBufferOffsetAlignment,[i,a]=this._syncBindings(t,n*r),o=r/4;Pe(e,this._pool,(e,n)=>this._upload(t,e,n),({target:e,plan:n},s,c)=>{let l=new Float32Array(Math.max(1,s.length+c.length)*o);if(s.forEach(([e],t)=>{l.set(w(e,this._luts.row(e.colormap),n.invert),t*o)}),c.length){let e=new Uint32Array(l.buffer);c.forEach(([t],n)=>{e.set(ee(t),(s.length+n)*o)})}t.queue.writeBuffer(a,0,l);let u=t.createCommandEncoder(),d=t=>{let n=u.beginRenderPass({colorAttachments:[{view:t.createView(),loadOp:`clear`,clearValue:{r:0,g:0,b:0,a:1},storeOp:`store`}]});return n.setViewport(1,1,e.width,e.height,0,1),n},f=d(e.texture);s.forEach(([,e],a)=>{f.setPipeline(this._pipeline(t,zr[e.format],n.additive)),f.setBindGroup(0,i,[a*r]),f.setBindGroup(1,e.group),f.draw(3)}),e.labels&&(f.end(),f=d(e.labels)),c.forEach(([e,a],o)=>{f.setPipeline(this._pipeline(t,zr[a.format],n.additive,!0)),f.setBindGroup(0,i,[(s.length+o)*r]),f.setBindGroup(1,a.group),f.setBindGroup(2,this._table(t,e.table)),f.draw(3)}),f.end(),t.queue.submit([u.finish()])})}_syncBindings(e,t){let n=this._lutTexture;n&&this._lutVersion===this._luts.version||(n?.destroy(),n=e.createTexture({size:[256,Math.max(1,this._luts.rows)],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST}),this._lutTexture=n,this._luts.rows&&e.queue.writeTexture({texture:n},this._luts.data,{bytesPerRow:1024},[256,this._luts.rows]),this._lutVersion=this._luts.version,this._group=null);let r=this._uniform;return(!r||r.size<t)&&(r?.destroy(),r=e.createBuffer({size:t,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this._uniform=r,this._group=null),this._group??=e.createBindGroup({layout:this._groupLayout(e),entries:[{binding:0,resource:{buffer:r,size:32}},{binding:1,resource:n.createView()}]}),[this._group,r]}_groupLayout(e){return this._layout??=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:32}},{binding:1,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:`unfilterable-float`}}]}),this._layout}_rawLayout(e,t){let n=this._rawLayouts.get(t);return n||(n=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:t===`float`?`unfilterable-float`:t}}]}),this._rawLayouts.set(t,n)),n}_pipeline(e,t,n,r=!1){let i=`${t}${n}${r}`,a=this._pipelines.get(i);if(!a){let o=e.createShaderModule({code:r?Hr(t):Vr(t)}),s=[this._groupLayout(e),this._rawLayout(e,t)];r&&s.push(this._labelLayout(e));let c={operation:n?`add`:`max`,srcFactor:`one`,dstFactor:`one`};a=e.createRenderPipeline({layout:e.createPipelineLayout({bindGroupLayouts:s}),vertex:{module:o,entryPoint:`vertex_main`},fragment:{module:o,entryPoint:`fragment_main`,targets:[{format:`rgba8unorm`,blend:{color:c,alpha:c}}]},primitive:{topology:`triangle-list`}}),this._pipelines.set(i,a)}return a}_labelLayout(e){return this._tableLayout??=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT,texture:{sampleType:`uint`}}]}),this._tableLayout}_table(e,t){let n=this._tables.get(t);if(!n){let r=t.colors.length/t.width,i=e.createTexture({size:[t.width,r],format:`rgba8uint`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});e.queue.writeTexture({texture:i},t.colors,{bytesPerRow:t.width*4},[t.width,r]),n={texture:i,group:e.createBindGroup({layout:this._labelLayout(e),entries:[{binding:0,resource:i.createView()}]})},this._tables.set(t,n)}return n.group}_upload(e,t,n){let r=k(t.samples),[i,a]=Br[r],o=t.width*t.height,s=e.createTexture({size:[t.width,t.height],format:i,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});return e.queue.writeTexture({texture:s},t.samples.subarray(n*o,(n+1)*o),{bytesPerRow:t.width*a},[t.width,t.height]),{texture:s,group:e.createBindGroup({layout:this._rawLayout(e,zr[r]),entries:[{binding:0,resource:s.createView()}]}),format:r}}destroy(){this.clear(),this._lutTexture?.destroy(),this._uniform?.destroy(),this._tableLayout=null,this._lutTexture=null,this._uniform=null,this._group=null,this._lutVersion=-1,this._layout=null,this._rawLayouts.clear(),this._pipelines.clear()}},Wr=class extends _{constructor(...e){super(...e),this.device=null,this._scratch=null}create(e,t,{slide:n,level:r,col:i,row:a}){return{texture:this.device.createTexture({size:[e+2,t+2],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC|GPUTextureUsage.RENDER_ATTACHMENT}),width:e,height:t,slide:n,level:r,col:i,row:a}}_maxTexture(){return this.device.limits.maxTextureDimension2D}_writeSource(e,t,n,r){this.device.queue.copyExternalImageToTexture({source:t},{texture:e.texture,origin:[1,1]},[n,r])}_copy(e){let t=this.device,n=1;for(let[t,r]of e)t||(n=Math.max(n,r.width+2,r.height+2));(!this._scratch||this._scratch.width<n)&&(this._scratch?.destroy(),this._scratch=t.createTexture({size:[n,n],format:`rgba8unorm`,usage:GPUTextureUsage.COPY_SRC|GPUTextureUsage.COPY_DST}));let r=this._scratch,i=t.createCommandEncoder(),a=null;for(let[t,n,o]of e)!t&&n!==a&&(i.copyTextureToTexture({texture:n.texture},{texture:r},[n.width+2,n.height+2]),a=n),i.copyTextureToTexture({texture:t?.texture??r,origin:[o.srcX,o.srcY]},{texture:n.texture,origin:[o.x,o.y]},[o.width,o.height]);t.queue.submit([i.finish()])}destroy(){super.destroy(),this._scratch?.destroy(),this._scratch=null}},Gr=(e,t)=>`
override nearest = false;
// A mixed fused tile's label channels (slideFuse.ts fuseTarget), combined
// nearest with the intensity: 0 none, 1 max, 2 saturating sum.
override labelBlend = 0u;
struct U {
  mvp: mat4x4f,
  rgbScale: vec4f,
  rgbOffset: vec4f,
};
@group(0) @binding(0) var<uniform> u: U;
@group(0) @binding(1) var samp: sampler;
@group(0) @binding(2) var nearestSamp: sampler;
@group(1) @binding(0) var tileTex: texture_2d<f32>;
@group(1) @binding(1) var labelTex: texture_2d<f32>;
${I(2,e)}
${Ue(t)}
${m}
struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) uv: vec2f,
};

@vertex
fn vertex_main(@location(0) pos: vec3f, @location(1) uv: vec2f) -> VertexOutput {
  var out: VertexOutput;
  out.position = u.mvp * vec4f(pos, 1.0);
  out.uv = uv;
  return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
  var c: vec4f;
  if (nearest) {
    // Clamp to the interior's edge texels so the gutter never shows.
    let size = vec2f(textureDimensions(tileTex));
    c = textureSample(tileTex, nearestSamp, clamp(in.uv * size, vec2f(1.5), size - 1.5) / size);
  } else {
    c = textureSample(tileTex, samp, in.uv);
  }
  let iSize = vec2i(textureDimensions(tileTex));
  let rgb = blendLabel(c.rgb, in.uv * vec2f(iSize), iSize, labelBlend);
  return vec4f(applyColorLut(applyRgbWindow(rgb)), c.a);
}
`,Kr=class extends ke{constructor(){super(new Wr,new Ur,e=>{e.texture.destroy(),e.labels?.destroy()}),this._pipelines=/* @__PURE__ */ new Map,this._pipelineFor=null,this._uniformBGL=null,this._textureBGL=null,this._sampler=null,this._nearestSampler=null,this._slots=[],this._slotsUsed=0,this._pass=null,this._retired=[],this._drawn=[],this._annTexture=null,this._annGroup=null,this._annVertexBuffer=null,this._luts=null,this._annW=0,this._annH=0}init(e,t,n){if(this.isReady)return;this._gutter.device=e,this._fuser.device=e,this._sampler=V(e),this._nearestSampler=e.createSampler({magFilter:`nearest`,minFilter:`nearest`}),this._uniformBGL=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{type:`uniform`}},{binding:1,visibility:GPUShaderStage.FRAGMENT,sampler:{}},{binding:2,visibility:GPUShaderStage.FRAGMENT,sampler:{}}]}),this._textureBGL=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.FRAGMENT,texture:{}},{binding:1,visibility:GPUShaderStage.FRAGMENT,texture:{}}]});let r=Lr(e);this._luts=new Rr(e,r,this._sampler),this._pipelineFor=(i,a,o,s)=>{let c=H(e,{module:e.createShaderModule({code:Gr(i,a)}),bindGroupLayouts:[this._uniformBGL,this._textureBGL,...i?[r]:[]],format:t,msaaCount:n,depthStencil:{depthWriteEnabled:!1,depthCompare:`less`,format:`depth24plus`},buffers:[{arrayStride:20,attributes:[{format:`float32x3`,offset:0,shaderLocation:0},{format:`float32x2`,offset:12,shaderLocation:1}]}]});return c.fragment&&(c.fragment.constants={nearest:+!!o,labelBlend:s}),e.createRenderPipeline(c)},this.isReady=!0}_pipeline(e,t,n,r=!1){let i=(r?12:0)+(e?6:0)+(t?3:0)+n,a=this._pipelines.get(i);return!a&&this._pipelineFor&&(a=this._pipelineFor(e,r,t,n),this._pipelines.set(i,a)),a??null}_nextSlot(e,t,n,r){if(!this._uniformBGL||!this._sampler||!this._nearestSampler)return null;if(t!==this._pass){this._pass=t,this._slotsUsed=0;for(let e of this._retired)e.destroy();this._retired=[],this._beginTextureFrame(r)}let i=this._slots[this._slotsUsed];if(!i){let t=B(e,96);i={uniform:t,group:e.createBindGroup({layout:this._uniformBGL,entries:[{binding:0,resource:{buffer:t}},{binding:1,resource:this._sampler},{binding:2,resource:this._nearestSampler}]}),vertex:null,vertexBytes:0,builtTiles:[],builtFor:null,insets:[],bg:null},this._slots.push(i)}return this._slotsUsed++,e.queue.writeBuffer(i.uniform,0,n),i}_buildVertices(e,t,n,r,i){let a=Ce(n,r,i,t.insets);(!t.vertex||t.vertexBytes<a.byteLength)&&(t.vertex&&this._retired.push(t.vertex),t.vertexBytes=a.byteLength*2,t.vertex=e.createBuffer({size:t.vertexBytes,usage:GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST})),e.queue.writeBuffer(t.vertex,0,a),t.builtTiles=n,t.builtFor={slide:r,pixelToWorld:i}}_textureFor(e,t,n,r){if(!this._textureBGL)return null;let i=Re(this._fuser,this._gutter,this._textures,n,t,r,!0,!1);return i?i.group?i:Object.assign(i,{group:this._group(e,i.texture,i.labels)}):null}_group(e,t,n){let r=t.createView();return e.createBindGroup({layout:this._textureBGL,entries:[{binding:0,resource:r},{binding:1,resource:n?n.createView():r}]})}_absentGroup(e,t,n){if(!this._textureBGL)return null;if(!t.bg){let r=e.createTexture({size:[1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST});t.bg={texture:r,group:this._group(e,r),source:/* @__PURE__ */ new Float64Array(4)},he(n.backgroundColor,t.bg.source,this._bgColor,!1)}else if(!he(n.backgroundColor,t.bg.source,this._bgColor,!0))return t.bg.group;return e.queue.writeTexture({texture:t.bg.texture},this._bgColor,{bytesPerRow:4},[1,1]),t.bg.group}draw(e,n,r,i,a,o){let s=this._pipeline(!1,!1,0);if(!this.isReady||!s)return;let c=this._gatherTiles(a,i),l=this._cached,u=this._ats,d=this._nextSlot(e,n,r,c);if(!d)return;let f=this._drawn;re(this._textures,u,l,t=>this._textureFor(e,a,u[t],l[t]),f),this._fuser.flush(this._gutter,this._textures,!0);let p=d.builtFor;d.vertex&&Je(i,d.builtTiles)&&p?.slide===a&&p.pixelToWorld===o||this._buildVertices(e,d,i,a,o);let m=d.vertex;if(!m)return;n.setBindGroup(0,d.group),n.setVertexBuffer(0,m);let h=o&&a.manifest.backgroundColor?this._absentGroup(e,d,a):null;h&&(n.setPipeline(s),n.setBindGroup(1,h),n.draw(4));let g=!!(a.displayColorLut&&this._luts);g&&this._luts&&a.displayColorLut&&n.setBindGroup(2,this._luts.group(a.displayColorLut));let _=a.rgbWindow;_&&e.queue.writeBuffer(d.uniform,64,_);let v=a.channelBlend===`additive`?2:1,y=null;for(let r=0;r<i.length;r++){let a=f[r];if(!a)continue;let o=i[r],s=d.insets[r];(a.width!==s.width||a.height!==s.height)&&(d.insets[r]=a,e.queue.writeBuffer(m,(r+1)*80,t(o,a)));let c=this._pipeline(g,this.isNearestInterpolation||a.nearest===!0,a.labels?v:0,_!==null&&a.fused===void 0);c!==y&&c&&(y=c,n.setPipeline(c)),n.setBindGroup(1,a.group),n.draw(4,1,(r+1)*4)}}drawAnnotation(e,t,n,r){let i=this._pipeline(!1,!1,0);if(!this.isReady||!i||!this._textureBGL||(this._annTexture&&this._annW===r.width&&this._annH===r.height||(this._annTexture&&this._annTexture.destroy(),this._annTexture=e.createTexture({size:[r.width,r.height,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.RENDER_ATTACHMENT}),this._annW=r.width,this._annH=r.height,this._annGroup=this._group(e,this._annTexture),this._annVersion=-1),this._annVersion!==r.version&&(e.queue.writeTexture({texture:this._annTexture},r.rgba,{bytesPerRow:r.width*4,rowsPerImage:r.height},{width:r.width,height:r.height}),this._annVersion=r.version),!this._annGroup))return;if(this._annCorners!==r.corners){let t=ne(r.corners);this._annVertexBuffer??=e.createBuffer({size:t.byteLength,usage:GPUBufferUsage.VERTEX|GPUBufferUsage.COPY_DST}),e.queue.writeBuffer(this._annVertexBuffer,0,t),this._annCorners=r.corners}let a=this._nextSlot(e,t,n,!1);a&&(a.annGroup??=e.createBindGroup({layout:this._uniformBGL,entries:[{binding:0,resource:{buffer:a.uniform}},{binding:1,resource:e.createSampler({magFilter:`nearest`,minFilter:`linear`})},{binding:2,resource:this._nearestSampler}]}),t.setPipeline(i),t.setBindGroup(0,a.annGroup),t.setBindGroup(1,this._annGroup),t.setVertexBuffer(0,this._annVertexBuffer),t.draw(4))}destroy(){this._destroyBase(),this._luts?.clear(),this._luts=null;for(let e of this._slots)e.uniform.destroy(),e.vertex?.destroy(),e.bg?.texture.destroy();for(let e of this._retired)e.destroy();this._annTexture?.destroy(),this._annVertexBuffer?.destroy(),this._annTexture=null,this._annVertexBuffer=null,this._annGroup=null,this._slots=[],this._retired=[],this._slotsUsed=0,this._pass=null,this._pipelines.clear(),this._pipelineFor=null,this._uniformBGL=null,this._textureBGL=null,this._sampler=null,this._nearestSampler=null}},qr=`
struct ThumbnailUniforms {
    canvasSize: vec2f,
    texSize: vec2f,
};

@group(0) @binding(0) var<uniform> u: ThumbnailUniforms;
@group(0) @binding(1) var thumbTex: texture_2d<f32>;
@group(0) @binding(2) var thumbSampler: sampler;

struct VertexOutput {
    @builtin(position) position: vec4f,
    @location(0) uv: vec2f,
};

@vertex
fn vertex_main(@builtin(vertex_index) vIdx: u32) -> VertexOutput {
    var pos = vec2f(0.0);
    if (vIdx == 1u) { pos.x = 1.0; }
    else if (vIdx == 2u) { pos.y = 1.0; }
    else if (vIdx == 3u) { pos.x = 1.0; pos.y = 1.0; }

    // Aspect-ratio-correct "contain" fit
    let canvasAspect = u.canvasSize.x / u.canvasSize.y;
    let texAspect = u.texSize.x / u.texSize.y;
    var scale = vec2f(1.0);
    if (texAspect > canvasAspect) {
        // Image wider than canvas — letterbox top/bottom
        scale.y = canvasAspect / texAspect;
    } else {
        // Image taller than canvas — pillarbox left/right
        scale.x = texAspect / canvasAspect;
    }
    let offset = (vec2f(1.0) - scale) * 0.5;
    let ndc = (offset + pos * scale) * 2.0 - 1.0;

    var out: VertexOutput;
    out.position = vec4f(ndc.x, -ndc.y, 0.0, 1.0);
    out.uv = pos;
    return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
    return textureSample(thumbTex, thumbSampler, in.uv);
}
`,Jr=class extends T{constructor(...e){super(...e),this._pipeline=null,this._bindLayout=null,this._sampler=null,this._texture=null,this._paramsBuffer=null,this._bindGroup=null,this._texWidth=0,this._texHeight=0}async init(e,t,n){this.isReady||=(this._sampler=V(e),this._bindLayout=Nt(e,GPUShaderStage.VERTEX),this._pipeline=e.createRenderPipeline(H(e,{module:e.createShaderModule({code:qr}),bindGroupLayouts:[this._bindLayout],format:t,msaaCount:n,depthStencil:z()})),this._paramsBuffer=B(e,16),!0)}async loadThumbnail(e,t){this.isReady&&this._bindLayout&&this._sampler&&this._paramsBuffer&&(this._texture&&=(this._texture.destroy(),null),this._texture=await Qt(e,t),this._texWidth=this._texture.width,this._texHeight=this._texture.height,this._bindGroup=e.createBindGroup({layout:this._bindLayout,entries:[{binding:0,resource:{buffer:this._paramsBuffer}},{binding:1,resource:this._texture.createView()},{binding:2,resource:this._sampler}]}))}resize(e,t,n){this._paramsBuffer&&e.queue.writeBuffer(this._paramsBuffer,0,new Float32Array([t,n,this._texWidth,this._texHeight]))}draw(e,t){this._pipeline&&this._bindGroup&&(t.setPipeline(this._pipeline),t.setBindGroup(0,this._bindGroup),t.draw(4))}hasTexture(){return this._texture!==null}destroy(){this._texture&&=(this._texture.destroy(),null),this._paramsBuffer&&=(this._paramsBuffer.destroy(),null),this._bindGroup=null,this._sampler=null,this._pipeline=null,this._bindLayout=null,this.isReady=!1}},Q=/* @__PURE__ */ new WeakMap;function Yr(e,t,n,r,i,a,o,s,c){if(t.width<s||t.height<c)return;let l=Math.max(0,-a),u=Math.max(0,-o),d=Math.max(0,a),f=Math.max(0,o),p=Math.min(s-l,r-d),m=Math.min(c-u,i-f);p<=0||m<=0||e.copyTextureToTexture({texture:t,origin:{x:l,y:u}},{texture:n,origin:{x:d,y:f}},{width:p,height:m})}var $=`depth24plus`,Xr=[{name:`phong`,frag:`fragment_phong`,xray:!0},{name:`crevice`,frag:`fragment_crevice`,xray:!0},{name:`flat`,frag:`fragment_flat`,vert:`vertex_flat`,xray:!0},{name:`harmonics`,frag:`fragment_harmonics`,xray:!0},{name:`matte`,frag:`fragment_matte`,xray:!0},{name:`studio`,frag:`fragment_studio`,xray:!0},{name:`outline`,frag:`fragment_outline`,xray:!0},{name:`rim`,frag:`fragment_rim`,xray:!0},{name:`silhouette`,frag:`fragment_silhouette`,xray:!0},{name:`toon`,frag:`fragment_toon`,xray:!0},{name:`vertexColor`,frag:`fragment_vertexColor`,xray:!0}],Zr=class extends Ie{get sampleCount(){return this.isAntiAlias?4:1}suppressSubCanvasBounds(){let e=this._isSubCanvasBounds;return this._isSubCanvasBounds=!1,()=>{this._isSubCanvasBounds=e}}constructor(e,t,n={}){super(e,t,n,`NVView`),this._backendName=`WebGPU`,this._isWebGPU=!0,this._cinematicUnavailableMsg=`cinematic unavailable; drawing COMPOSITE`,this.device=null,this._deviceLost=!1,this._destroyed=!1,this.context=null,this.preferredCanvasFormat=`bgra8unorm`,this.msaaTexture=null,this.depthTexture=null,this.crosshairRenderer=new Sn,this.maxTextureDimension2D=0,this.maxTextureDimension3D=0,this.lineRenderer=new ft,this.boxLineRenderer=new Ft,this.compassRenderer=new vn,this.polygonRenderer=new In,this.polygon3DRenderer=new Bn,this.fontRenderer=new Pn,this.colorbarRenderer=new tn,this.sliceRenderer=new Fr,this.meshBindGroupLayout=null,this.crosscut2BindGroupLayout=null,this.meshPipelines=null,this.meshXRayPipelines=null,this.orientCubeGpu=null,this.thumbnailRenderer=new Jr,this.slidePlaneRenderer=new Kr,this.cinematicRenderer=new Ut,this._boundsColorTexture=null,this._sceneCapture=new Or,this._depthTextureView=null,this._msaaTextureView=null,this._uniformScratch=/* @__PURE__ */ new Float32Array(60),this._bench=null,this.volumeRenderer=new Dr(ot(n.matcaps)),this.sliceRenderer.setDrawingStore(this.volumeRenderer.drawingStore)}async init(){await this._initWebGPU(),await this._createResources(),await this._createPipelines(),await this.updateBindGroups()}async _createPipelines(){let e=this.device;if(!e)return;this.meshBindGroupLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|GPUShaderStage.FRAGMENT,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:240}}]});let t=this.preferredCanvasFormat,n=this.sampleCount,r=this.meshBindGroupLayout,i=e.createPipelineLayout({bindGroupLayouts:[r]});this.crosscut2BindGroupLayout=e.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX,buffer:{type:`read-only-storage`}},{binding:1,visibility:GPUShaderStage.VERTEX,buffer:{type:`read-only-storage`}},{binding:2,visibility:GPUShaderStage.VERTEX,buffer:{type:`read-only-storage`,hasDynamicOffset:!0}}]});let a=e.createPipelineLayout({bindGroupLayouts:[r,this.crosscut2BindGroupLayout]}),o={},s={};for(let r of Xr)o[r.name]=G(e,t,n,i,r.frag,$,r.vert??`vertex_main`),r.xray&&(s[r.name]=G(e,t,n,i,r.frag,$,r.vert??`vertex_main`,`greater`,!1));let c=G(e,t,n,i,`fragment_crosscut`,$,`vertex_main`,`always`,!1,`none`);o.crosscut=c,s.crosscut=c,o.crosscut2=ln(e,t,n,a),o.vertexColorNoDepth=G(e,t,n,i,`fragment_vertexColor`,$,`vertex_main`,`always`,!1),this.meshPipelines=o,this.meshXRayPipelines=s,this.crosshairRenderer.init(e,r),this._createOrientCube(e,r),An(e,this.volumeRenderer.bindLayout,this.meshBindGroupLayout)}_createOrientCube(e,t){let{vertexData:n,indices:r}=this._createOrientCubeGeometry(),i=e.createBuffer({size:n.byteLength,usage:GPUBufferUsage.VERTEX,mappedAtCreation:!0});new Uint8Array(i.getMappedRange()).set(new Uint8Array(n)),i.unmap();let a=e.createBuffer({size:r.byteLength,usage:GPUBufferUsage.INDEX,mappedAtCreation:!0});new Uint32Array(a.getMappedRange()).set(r),a.unmap();let o=e.createBuffer({size:32768,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),s=e.createBindGroup({layout:t,entries:[{binding:0,resource:{buffer:o,size:240}}]});this.orientCubeGpu={vertexBuffer:i,indexBuffer:a,uniformBuffer:o,indexCount:r.length,bindGroup:s,alignedMeshSize:256}}get bench(){return this._bench||=new pt(this),this._bench}_getDevice(){return this.device}_isDeviceLost(){return this._deviceLost}_checkRenderReady(){return!this.device||!this.context||!this.depthTexture||this._deviceLost||!this.canvas.parentNode?`skip`:this.isBusy||!this.fontRenderer.isReady?`retry`:`ok`}_prepareFrameTarget(){let e=this.device;if(!e||!this.context||!this.depthTexture)return null;let t=this._bench?.targetOverride??this.context.getCurrentTexture(),n=!!(this._isSubCanvasBounds&&this._boundsColorTexture),r=n?this._boundsColorTexture?.createView():t.createView();if(!r)return null;let i=this.isAntiAlias&&this.msaaTexture?r:void 0;this.isAntiAlias&&this.msaaTexture&&!this._msaaTextureView&&(this._msaaTextureView=this.msaaTexture.createView());let a=this.isAntiAlias&&this._msaaTextureView?this._msaaTextureView:r;return this._depthTextureView||=this.depthTexture.createView(),{device:e,canvasTexture:t,renderView:a,resolveTarget:i,depthView:this._depthTextureView,isSub:n}}_renderThumbnail(e,t){let n=e.device.createCommandEncoder(),r=n.beginRenderPass({colorAttachments:[{view:e.renderView,resolveTarget:e.resolveTarget,loadOp:`clear`,clearValue:t.scene.backgroundColor,storeOp:`store`}],depthStencilAttachment:{view:e.depthView,depthClearValue:1,depthLoadOp:`clear`,depthStoreOp:`store`}});r.setViewport(0,0,this._boundsWidth,this._boundsHeight,0,1),this.thumbnailRenderer.draw(e.device,r),r.end(),e.isSub&&this._copyBoundsToCanvas(n,e.canvasTexture),$e(),e.device.queue.submit([n.finish()])}_setColorbarContentRect(e,t){this.colorbarRenderer.setContentRect(e,t)}_beginMainPass(e,t){let n=e.device.createCommandEncoder(),r=n.beginRenderPass({colorAttachments:[{view:e.renderView,resolveTarget:e.resolveTarget,loadOp:`clear`,clearValue:t.scene.backgroundColor,storeOp:`store`}],depthStencilAttachment:{view:e.depthView,depthClearValue:1,depthLoadOp:`clear`,depthStoreOp:`store`}});return{device:e.device,commandEncoder:n,pass:r,canvasTexture:e.canvasTexture,isSub:e.isSub,cinematicEncoder:null,crosshairSlot:0}}_ensureCinematic(e){return this.cinematicRenderer.ensure(e,this.sampleCount,this.preferredCanvasFormat)}_prepareCinematic(e,t,n,r,i,a,o){return e.cinematicEncoder=e.device.createCommandEncoder(),this.cinematicRenderer.prepare(e.cinematicEncoder,t,n,r,i,a,o)}_tileRect(e){return e}_setTileViewport(e,t){e.pass.setViewport(t[0],t[1],t[2],t[3],0,1)}_afterBindTileVolume(e){this.volumeRenderer.updateBindGroup(e.device)}_drawChunkedSliceFloor(e,t,n,r,i,a,o,s,c,l,u){this.sliceRenderer.draw(e.device,e.pass,n,i,a,o,s,t,c,l,1,0,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader,{volumeTexture:r,transform:u,slot:0,chunkIndex:-1,useBaseSlot:!0})}_drawChunkedSliceTile(e,t,n,r,i,a,o,s,l,u,d,f,p){this.sliceRenderer.draw(e.device,e.pass,n,o,s,l,u,t,d,f,1,p,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader,{volumeTexture:a,transform:c(r.plan,i),slot:i,chunkIndex:i,overlayTexture:r.overlayChunks?r.overlayChunks[i]:void 0,paqdTexture:r.paqdChunks?r.paqdChunks[i]:void 0,fadeAlpha:this.volumeRenderer.activeChunkedSliceFade(i)})}_drawSingleSlice(e,t,n,r,i,a,o,s,c,l){this.sliceRenderer.draw(e.device,e.pass,n,r,i,a,o,t,s,c,1,l,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader)}_drawCinematicTile(e,t){e.cinematicEncoder&&this.cinematicRenderer.draw(e.cinematicEncoder,e.pass,t)}_drawVolume3D(e,t,n,r,i,a,o,s,c){let l=this.model;this.volumeRenderer.draw(e.device,e.pass,t,n,r,i,a,o,l.volume.illumination,s,l.scene.clipPlaneColor,l.clipPlanes,l.scene.isClipPlaneCutaway,l.volume.paqdUniforms,l.volume.transmittanceCutoff,c)}_drawOverlayChunked3D(e,t,n,r,i,a,o,s){let c=this.model;this.volumeRenderer.drawOverlayChunked(e.device,e.pass,t,n,r,i,a,o,c.volume.illumination,s,c.scene.clipPlaneColor,c.clipPlanes,c.scene.isClipPlaneCutaway,c.volume.paqdUniforms,c.volume.transmittanceCutoff)}_drawTileCrosshair(e,t,n,r,i,a,o,s){let c=this.meshPipelines?.phong;if(!c)return-1;let l=e.crosshairSlot++;this.crosshairRenderer.update(this.model,i,l),this.crosshairRenderer.draw(e.device,e.pass,c,a,o,t,r,l);let u=t+n,d=this.meshXRayPipelines?.phong;return s>0&&d&&u<128&&this.crosshairRenderer.drawXRay(e.device,e.pass,d,a,o,u,r,s,l),l}_writeMeshUniform(e,t,n,r,i,a,o,s,c){if(!t.uniformBuffer)return null;let l=t.alignedMeshSize??256,u=Math.trunc(r*l);if(!Number.isFinite(u))return null;let d=this._uniformScratch;return d.set(i,0),d.set(a,16),d.set(n.clipPlane,32),d[36]=o,d.set(Ze(n),37),d.set(s,40),d.set(c,44),e.queue.writeBuffer(t.uniformBuffer,u,d),u}_drawTileMeshes(e,t,n,r,i,a,o,s,c,l,u,d,f,p,m,h){let{device:g,pass:_}=e,v=e=>_.setViewport(i[0],i[1],i[2],i[3],0,e);if(l&&v(Oe),a.length>0&&this.meshPipelines)for(let e of a){let r=this._getMeshGpu(e);if(!r?.uniformBuffer||!r.vertexBuffer||!r.indexBuffer)continue;let i=u&&r.sliceShaderType||r.shaderType||`phong`,a=i===`crosscut2`,l=this._writeMeshUniform(g,r,e,t,a?o:s,c,e.opacity??1,d,f);if(l===null)continue;let p=this.meshPipelines[i];p&&(_.setPipeline(p),_.setBindGroup(0,r.bindGroup,[l]),a?this.crosscut2BindGroupLayout&&mn(g,_,this.crosscut2BindGroupLayout,e,r,f,t,n):(_.setVertexBuffer(0,r.vertexBuffer),_.setIndexBuffer(r.indexBuffer,`uint32`),_.drawIndexed(r.indexCount)))}l&&v(1);let y=t+n;if(p>0&&this.meshXRayPipelines){if(h>=0){let e=this.meshXRayPipelines.phong;e&&this.crosshairRenderer.drawXRay(g,_,e,m,c,y,r,p,h)}if(a.length>0){l&&v(Oe);for(let e of a){let t=this._getMeshGpu(e);if(!t?.uniformBuffer||!t.vertexBuffer||!t.indexBuffer)continue;let n=this._writeMeshUniform(g,t,e,y,s,c,(e.opacity??1)*p,d,f);if(n===null)continue;let r=u&&t.sliceShaderType||t.shaderType||`phong`,i=this.meshXRayPipelines[r];i&&(_.setPipeline(i),_.setBindGroup(0,t.bindGroup,[n]),_.setVertexBuffer(0,t.vertexBuffer),_.setIndexBuffer(t.indexBuffer,`uint32`),_.drawIndexed(t.indexCount))}l&&v(1)}}}_drawAnnotations3D(e,t,n){this.polygon3DRenderer.draw(e.device,e.pass,t,n),this.polygon3DRenderer.drawXRay(e.device,e.pass,t,n,.5)}_drawSlidePlane(e,t,n,r){this.slidePlaneRenderer.draw(e.device,e.pass,t,n,r.slide,r.pixelToWorld),r.annotation&&this.slidePlaneRenderer.drawAnnotation(e.device,e.pass,t,r.annotation)}_canDrawOrientCube(){return this.orientCubeGpu!==null&&this.meshPipelines!==null}_drawOrientCube(e,t,n){let r=this.orientCubeGpu,i=this.meshPipelines?.vertexColorNoDepth;if(!r||!i)return;let a=Ee(),o=Math.trunc(t*(r.alignedMeshSize??0)),s=this._uniformScratch;s.set(n,0),s.set(a,16),s.fill(0,32),s[36]=1,e.device.queue.writeBuffer(r.uniformBuffer,o,s),e.pass.setPipeline(i),e.pass.setBindGroup(0,r.bindGroup,[o]),e.pass.setVertexBuffer(0,r.vertexBuffer),e.pass.setIndexBuffer(r.indexBuffer,`uint32`),e.pass.drawIndexed(r.indexCount)}_drawCompasses(e,t){this.compassRenderer.draw(e.device,e.pass,t)}_setFullViewport(e){e.pass.setViewport(0,0,this._boundsWidth,this._boundsHeight,0,1)}_drawColorbars(e){this.colorbarRenderer.draw(e.device,e.pass)}_drawPolygonsAndText(e,t,n){t&&this.polygonRenderer.draw(e.device,e.pass,t),this.fontRenderer.draw(e.device,e.pass,n)}_drawLinesAndBoxes(e,t,n,r){let i=this._boundsWidth,a=this._boundsHeight;if(this.lineRenderer.draw(e.device,e.pass,this.preferredCanvasFormat,this.sampleCount,$,t,i,a),n){let t=e.isSub?i:e.canvasTexture.width,o=e.isSub?a:e.canvasTexture.height;this.boxLineRenderer.draw(e.device,e.pass,n,r,t,o),e.pass.setViewport(0,0,i,a,0,1),e.pass.setScissorRect(0,0,t,o)}}_finishFrame(e,t){let n=this._sceneCapture.handle(e.device,e.commandEncoder,e.pass,e.isSub?this._boundsColorTexture:e.canvasTexture,this.preferredCanvasFormat,this.sampleCount,$);this.overlayDraw&&this.overlayDraw({handle:n,bounds:{x:this._boundsOffsetX,y:this._boundsOffsetY,width:this._boundsWidth,height:this._boundsHeight},dpr:this._dpr,settled:t}),n.pass.end(),e.isSub&&this._copyBoundsToCanvas(e.commandEncoder,e.canvasTexture),$e(),e.device.queue.submit(e.cinematicEncoder?[e.cinematicEncoder.finish(),e.commandEncoder.finish()]:[e.commandEncoder.finish()]),me()}_scheduleCinematicRefine(e){e.device.queue.onSubmittedWorkDone().then(()=>{requestAnimationFrame(()=>{this._cinematicScheduled=!1,this._destroyed||this.render()})}).catch(()=>{this._cinematicScheduled=!1})}async _buildColorbars(e){await this.colorbarRenderer.buildColorbars(e,this.model.collectColorbars(),this.model.scene.backgroundColor)}_clearOverlay(){this.volumeRenderer.clearOverlay()}async _maskOverlayByBackground(e){await this.volumeRenderer.maskOverlayByBackground(e)}_afterVolumeBindings(e){this.volumeRenderer.updateBindGroup(e),this.volumeRenderer.volumeTexture&&this.sliceRenderer.updateBindGroup(e,this.volumeRenderer.volumeTexture,this.volumeRenderer.overlayTexture,this.volumeRenderer.paqdTexture,this.volumeRenderer.paqdLutTexture)}_afterDrawingChange(e,t){t&&(this.sliceRenderer.invalidateDrawingBindGroups(),this.volumeRenderer.volumeTexture&&this.sliceRenderer.updateBindGroup(e,this.volumeRenderer.volumeTexture,this.volumeRenderer.overlayTexture,this.volumeRenderer.paqdTexture,this.volumeRenderer.paqdLutTexture),this.volumeRenderer.updateBindGroup(e))}_destroyDrawing(){this.volumeRenderer.destroyDrawing(),this.sliceRenderer.invalidateDrawingBindGroups()}_canRebuildMeshes(e){return e!==null&&this.meshBindGroupLayout!==null}_writeMeshVertices(e,t,n){return cn(e,t,n)}_uploadMeshGpu(e,t,n,r,i){let a=this.meshBindGroupLayout,o=sn(e,t,{shaderType:n}),s=o.uniformBuffer;return{vertexBuffer:o.vertexBuffer,indexBuffer:o.indexBuffer,uniformBuffer:s,indexCount:o.indexCount,bindGroup:s?e.createBindGroup({layout:a,entries:[{binding:0,resource:{buffer:s,size:240}}]}):null,alignedMeshSize:256,shaderType:n,sliceShaderType:r,uploadStamp:i}}_destroyMeshGpu(e,t){gn(t)}_canDepthPickTile(e,t){return t.isRender||!!e.screen}async _runDepthPick(e,t,n,r,i,a,o,s,c,l,u,d){let f=t.leftTopWidthHeight,p=this.model,m=Mn(n.normalizedX,n.normalizedY,f[2],f[3],a),h=this.volumeRenderer,g=null;if(u){let e=c[0].matRAS,t=c[0].volScale,n=h.volumeTexture;if(e&&t&&n){let r=[n.width,n.height,n.depthOrArrayLayers],i=[+!!p.scene.clipPlaneOverlay,1,p.volume.renderMode,0,1,0,+!l],a=h.sliceFrac,u=[...r,1,0,0,0,a[0],1,1,1,a[1],0,0,0,a[2],1,1,1,+!!p.volume.isAlphaClipDark,...r,1];g=new Float32Array([...m,...o,...e,...t,1,...s,1,p.volume.illumination,Math.min(c.length,2),+!!p.scene.isClipPlaneCutaway,0,...p.scene.clipPlaneColor,...p.clipPlanes,...p.volume.paqdUniforms,.95,...i,...u])}}let _=[];for(let e of d){let t=this._getMeshGpu(e);t?.uniformBuffer&&t.vertexBuffer&&t.indexBuffer&&_.push({bindGroup:t.bindGroup,vertexBuffer:t.vertexBuffer,indexBuffer:t.indexBuffer,indexCount:t.indexCount,uniformBuffer:t.uniformBuffer,uniformData:new Float32Array([...m,...o,...e.clipPlane,e.opacity??1,0,0,0,0,0,0,0]),alignedSize:t.alignedMeshSize??256})}return jn({device:e,volumeBindGroup:h.bindGroup,volumeVertexBuffer:h.vertexBuffer,volumeIndexBuffer:h.indexBuffer,volumeIndexCount:h.cube.indices.length,volumeParamsBuffer:h.paramsBuffer,volumeUniformData:g,meshes:_})}_copyBoundsToCanvas(e,t){let n=t.width,r=t.height,i=this._boundsColorTexture;this._isBoundsOffscreen||Yr(e,i,t,n,r,this._boundsOffsetX,this._boundsOffsetY,this._boundsWidth,this._boundsHeight);let a=Q.get(this.canvas);if(a)for(let i of a.views){if(i===this||i._isBoundsOffscreen)continue;let a=i._boundsColorTexture;a&&i._isSubCanvasBounds&&Yr(e,a,t,n,r,i._boundsOffsetX,i._boundsOffsetY,i._boundsWidth,i._boundsHeight)}}async _initWebGPU(){if(!navigator.gpu)throw Error(`WebGPU not supported in this browser`);let e=Q.get(this.canvas);if(e){this.device=e.device,this.context=e.context,this.preferredCanvasFormat=e.format,this.maxTextureDimension2D=e.maxTextureDimension2D,this.maxTextureDimension3D=e.maxTextureDimension3D,e.refCount++,e.views.add(this);return}let t=await navigator.gpu.requestAdapter();if(!t)throw Error(`Failed to get WebGPU adapter`);this.maxTextureDimension2D=t.limits.maxTextureDimension2D,this.maxTextureDimension3D=t.limits.maxTextureDimension3D;let n=t.info?.architecture??`unknown`,r=4294967292,i=Math.min(t.limits.maxBufferSize,r),a=Math.min(t.limits.maxStorageBufferBindingSize,r);if(t.limits.maxBufferSize<r&&h.warn(`GPU maxBufferSize is ${t.limits.maxBufferSize} (< 4 GB): large volumes may fail`),h.info(`WebGPU via ${n} maxTexture 2D:${this.maxTextureDimension2D} 3D:${this.maxTextureDimension3D} maxBuffer:${i} antiAlias:${this.isAntiAlias} ${te}`),this.device=await t.requestDevice({requiredFeatures:t.features.has(`timestamp-query`)?[`timestamp-query`]:[],requiredLimits:{maxBufferSize:i,maxStorageBufferBindingSize:a,maxTextureDimension2D:this.maxTextureDimension2D,maxTextureDimension3D:this.maxTextureDimension3D}}),this.device.lost.then(e=>{this._deviceLost=!0,e.reason===`destroyed`||this._destroyed||(h.error(`WebGPU device lost (${e.reason}): ${e.message}. Likely GPU out of memory — reduce maxChunkResidencyBytes or use a coarser level.`),this.onContextLost?.())}),this.context=this.canvas.getContext(`webgpu`),!this.context)throw Error(`Unable to initialize WebGPU context`);this.preferredCanvasFormat=navigator.gpu.getPreferredCanvasFormat(),this.context.configure({device:this.device,format:this.preferredCanvasFormat,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC,alphaMode:`premultiplied`}),Q.set(this.canvas,{device:this.device,context:this.context,format:this.preferredCanvasFormat,maxTextureDimension2D:this.maxTextureDimension2D,maxTextureDimension3D:this.maxTextureDimension3D,refCount:1,views:/* @__PURE__ */ new Set([this])})}async _createResources(){if(!this.device)return;let e=this.sampleCount,t=i(this.forceDevicePixelRatio);await this.boxLineRenderer.init(this.device,this.preferredCanvasFormat,e),await this.compassRenderer.init(this.device,this.preferredCanvasFormat,e),await this.polygonRenderer.init(this.device,this.preferredCanvasFormat,e),this.polygonRenderer.resize(this.device,this.canvas.width,this.canvas.height),await this.polygon3DRenderer.init(this.device,this.preferredCanvasFormat,e),await this.fontRenderer.init(this.device,this.preferredCanvasFormat,e,this.options.font),this.fontRenderer.resize(this.device,this.canvas.width,this.canvas.height,t,this.model.ui.fontScale,this.model.ui.fontMinSize),await this.colorbarRenderer.init(this.device,this.preferredCanvasFormat,e),this.colorbarRenderer.resize(this.device,this.canvas.width,this.canvas.height,this.fontRenderer.fontPx),await this.thumbnailRenderer.init(this.device,this.preferredCanvasFormat,e),await this.sliceRenderer.init(this.device,this.preferredCanvasFormat,e),this.slidePlaneRenderer.init(this.device,this.preferredCanvasFormat,e);let n=Math.min(this.maxTextureDimension3D,gt(this.device.limits)),{chunkLimit:r,chunkResidencyBytes:a}=this._resolveChunkOptions(n);await this.volumeRenderer.init(this.device,this.preferredCanvasFormat,e,r,a),this._applyChunkFadeMs()}resize(){if(!this.device||!this.context||!this.canvas.parentNode)return;let e=i(this.forceDevicePixelRatio),t=this.canvas.getBoundingClientRect(),n=Math.max(1,Math.floor(t.width*e)),r=Math.max(1,Math.floor(t.height*e)),a=this.canvas.width!==n||this.canvas.height!==r;if(a&&(this.canvas.width=n,this.canvas.height=r,this.context.configure({device:this.device,format:this.preferredCanvasFormat,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_DST|GPUTextureUsage.COPY_SRC,alphaMode:`premultiplied`})),this._resizeSelf(e),a){let t=Q.get(this.canvas);if(t)for(let n of t.views)n!==this&&(n._resizeSelf(e),n.render())}this.render()}_resizeSelf(e){this._dpr=e,this._computeBoundsPixels();let t=this._boundsWidth,n=this._boundsHeight;this._updateMultisampleTarget(),this.polygonRenderer.resize(this.device,t,n),this.fontRenderer.resize(this.device,t,n,e,this.model.ui.fontScale,this.model.ui.fontMinSize),this.colorbarRenderer.resize(this.device,t,n,this.fontRenderer.fontPx),this.thumbnailRenderer.resize(this.device,t,n)}_updateMultisampleTarget(){if(!this.device)return;let e=this._boundsWidth||this.canvas.width,t=this._boundsHeight||this.canvas.height;this.isAntiAlias?this.msaaTexture&&this.msaaTexture.width===e&&this.msaaTexture.height===t||(this.msaaTexture&&this.msaaTexture.destroy(),this._msaaTextureView=null,this.msaaTexture=this.device.createTexture({size:[e,t],sampleCount:this.sampleCount,format:this.preferredCanvasFormat,usage:GPUTextureUsage.RENDER_ATTACHMENT})):this.msaaTexture&&(this.msaaTexture.destroy(),this.msaaTexture=null,this._msaaTextureView=null),this._isSubCanvasBounds&&!this._isBoundsOffscreen?this._boundsColorTexture&&this._boundsColorTexture.width===e&&this._boundsColorTexture.height===t||(this._boundsColorTexture&&this._boundsColorTexture.destroy(),this._boundsColorTexture=this.device.createTexture({size:[e,t],format:this.preferredCanvasFormat,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC})):this._boundsColorTexture&&=(this._boundsColorTexture.destroy(),null),this._updateDepthTexture()}_updateDepthTexture(){if(!this.device)return;let e=this._boundsWidth||this.canvas.width,t=this._boundsHeight||this.canvas.height,n=this.sampleCount;this.depthTexture&&this.depthTexture.width===e&&this.depthTexture.height===t&&this.depthTexture.sampleCount===n||(this.depthTexture&&this.depthTexture.destroy(),this._depthTextureView=null,this.depthTexture=this.device.createTexture({size:[e,t],format:$,sampleCount:n,usage:GPUTextureUsage.RENDER_ATTACHMENT}))}destroy(){this._destroyed=!0,this._sceneCapture.destroy(),this.onChunkStream=null;for(let e of this.model.getVolumes())e.gpu&&delete e.gpu;this._destroyMeshResources(),this.crosshairRenderer.destroy(),this.orientCubeGpu&&=(gn(this.orientCubeGpu),null),this._bench?.destroy(),this._bench=null,this.msaaTexture&&=(this.msaaTexture.destroy(),null),this._msaaTextureView=null,this._boundsColorTexture&&=(this._boundsColorTexture.destroy(),null),this.depthTexture&&=(this.depthTexture.destroy(),null),this._depthTextureView=null,this.lineRenderer.destroy(),this.boxLineRenderer.destroy(),this.compassRenderer.destroy(),this.polygonRenderer.destroy(),this.polygon3DRenderer.destroy(),this.fontRenderer.destroy(),this.colorbarRenderer.destroy(),this.thumbnailRenderer.destroy(),this.cinematicRenderer.destroy(),this.sliceRenderer.destroy(),this.slidePlaneRenderer.destroy(),this.volumeRenderer.destroy();let e=Q.get(this.canvas);e?.views.delete(this)&&(e.refCount--,e.refCount<=0&&Q.delete(this.canvas)),this.device&&Q.get(this.canvas)?.device!==this.device&&(Nn(this.device),en(this.device)),this.device=null,this.context=null,this.meshBindGroupLayout=null,this.meshPipelines=null,this.meshXRayPipelines=null}},Qr=(e,t=!1)=>`
struct SlideUniforms {
  rect: vec4f, // clip-space x0, y0, x1, y1
  uvRect: vec4f, // u0, v0 (top), u1, v1 (bottom)
  opacity: f32,
  isPlaceholder: f32,
  showGrid: f32,
  isNearest: f32,
  placeholderColor: vec4f,
  gridColor: vec4f,
  // A mixed fused tile's label channels (slideFuse.ts fuseTarget), combined
  // nearest with the intensity: 0 none, 1 max, 2 saturating sum.
  labelBlend: vec4f,
  rgbScale: vec4f,
  rgbOffset: vec4f,
};

@group(0) @binding(0) var<uniform> u: SlideUniforms;
@group(0) @binding(1) var linearSampler: sampler;
@group(0) @binding(2) var nearestSampler: sampler;
@group(1) @binding(0) var slideTex: texture_2d<f32>;
@group(1) @binding(1) var labelTex: texture_2d<f32>;
${I(2,e)}
${Ue(t)}
${m}
struct VertexOutput {
  @builtin(position) position: vec4f,
  @location(0) uv: vec2f,
  @location(1) local: vec2f,
};

@vertex
fn vertex_main(@builtin(vertex_index) vIdx: u32) -> VertexOutput {
  // The unit quad corner, triangle-strip order TL, TR, BL, BR; select picks
  // the CPU's corners exactly.
  let c = vec2<bool>((vIdx & 1u) == 1u, vIdx >= 2u);
  var out: VertexOutput;
  out.position = vec4f(select(u.rect.xy, u.rect.zw, c), 0.0, 1.0);
  out.uv = select(u.uvRect.xy, u.uvRect.zw, c);
  out.local = select(vec2f(0.0), vec2f(1.0), c);
  return out;
}

@fragment
fn fragment_main(in: VertexOutput) -> @location(0) vec4f {
  var base = u.placeholderColor;
  if (u.isPlaceholder != 1.0) {
    // Tile textures carry a 1-texel gutter (slide/tileGutter.ts): sample the interior.
    let size = vec2f(textureDimensions(slideTex));
    let texel = in.uv * (size - 2.0) + 1.0;
    if (u.isNearest == 1.0) {
      // Nearest skips the gutter copies, yet an edge sample (uv at 0 or 1, or
      // past it under MSAA) would read the gutter: clamp to the edge texels.
      base = textureSample(slideTex, nearestSampler, clamp(texel, vec2f(1.5), size - 1.5) / size);
    } else {
      base = textureSample(slideTex, linearSampler, texel / size);
    }
    base = vec4f(
      applyColorLut(applyRgbWindow(blendLabel(base.rgb, texel, vec2i(size), u32(u.labelBlend.x)))),
      base.a,
    );
  }
  base.a = base.a * u.opacity;
  if (u.showGrid == 1.0) {
    // Quad-local: a cropped or flipped tile's grid still runs along its edges.
    let edge = min(min(in.local.x, 1.0 - in.local.x), min(in.local.y, 1.0 - in.local.y));
    let border = 1.0 - smoothstep(0.0, 0.018, edge);
    base = mix(
      base,
      vec4f(u.gridColor.rgb, max(base.a, u.gridColor.a)),
      border * u.gridColor.a,
    );
  }
  return base;
}
`,$r=128,ei=64,ti=[0,0,1,1];function ni(e,t,n,r,i,a){e[t+8]=n,e[t+9]=+!!r,e[t+10]=+!!i,e[t+11]=+!!a}var ri=class e extends le{constructor(e,t,n,r,i,a,o,s,c,l,u,d,f){super(new Wr,e=>new Ur(e),e=>{e.texture.destroy(),e.labels?.destroy()},f),this._windowPipelines=[null,null],this._msaaTexture=null,this._sceneCapture=new Or,this._uniformBuffer=null,this._uniformData=/* @__PURE__ */ new Float32Array,this._uniformGroup=null,this._textureGroups=/* @__PURE__ */ new WeakMap,this._lines=new ft,this._font=new Pn,this._gutter.device=t,this._fuser.device=t,this._luts=new Rr(t,s,c),this._lutLayout=s,this._canvas=e,this._device=t,this._context=n,this._pipeline=r,this._lutPipeline=i,this._uniformLayout=a,this._textureLayout=o;let p=t.limits.minUniformBufferOffsetAlignment;this._uniformStride=Math.ceil($r/p)*p,this._sampler=c,this._nearestSampler=t.createSampler({magFilter:`nearest`,minFilter:`nearest`,addressModeU:`clamp-to-edge`,addressModeV:`clamp-to-edge`}),this._placeholderTexture=l,this._format=u,this._sampleCount=d,this._ensureQuads(ei)}static async create(t,n={}){if(!navigator.gpu)return null;let r=await navigator.gpu.requestAdapter();if(!r)return null;let i=await r.requestDevice();if(!i)return null;let a=!1;try{let r=t.getContext(`webgpu`);if(!r)return null;let o=navigator.gpu.getPreferredCanvasFormat();r.configure({device:i,format:o,alphaMode:`opaque`,usage:GPUTextureUsage.RENDER_ATTACHMENT|GPUTextureUsage.COPY_SRC});let s=V(i),c=GPUShaderStage.FRAGMENT,l=i.createBindGroupLayout({entries:[{binding:0,visibility:GPUShaderStage.VERTEX|c,buffer:{type:`uniform`,hasDynamicOffset:!0,minBindingSize:$r}},{binding:1,visibility:c,sampler:{}},{binding:2,visibility:c,sampler:{}}]}),u=i.createBindGroupLayout({entries:[{binding:0,visibility:c,texture:{}},{binding:1,visibility:c,texture:{}}]}),d=Lr(i),f=n.antialias?4:1,p=i.createRenderPipeline(H(i,{module:i.createShaderModule({code:Qr(!1)}),bindGroupLayouts:[l,u],format:o,msaaCount:f})),m=i.createRenderPipeline(H(i,{module:i.createShaderModule({code:Qr(!0)}),bindGroupLayouts:[l,u,d],format:o,msaaCount:f})),h=i.createTexture({size:[1,1],format:`rgba8unorm`,usage:GPUTextureUsage.TEXTURE_BINDING|GPUTextureUsage.COPY_DST|GPUTextureUsage.RENDER_ATTACHMENT});i.queue.writeTexture({texture:h},new Uint8Array([255,255,255,255]),{bytesPerRow:4,rowsPerImage:1},[1,1]);let g=new e(t,i,r,p,m,l,u,d,s,h,o,f,n);return await g._initOverlay(),a=!0,g}finally{a||i.destroy()}}async _initOverlay(){let e=this._device;await this._font.init(e,this._format,this._sampleCount,dt,null)}_drawOverlay(e,t,n,r){if(!this.overlay||!this._font.isReady)return;let i=this._device;this._font.resize(i,t,n,r);let{lines:a,labels:o}=Se(this.overlay,this._font,ct,r,t,n);this._lines.draw(i,e,this._format,this._sampleCount,void 0,a,t,n),this._font.draw(i,e,o)}render(e,t){this._budget.sync(e);let n=this._placeholderTexture;if(!n)return;let[i,a,o]=this._prepareFrame(e,t);this._canvas.width!==a&&(this._canvas.width=a),this._canvas.height!==o&&(this._canvas.height=o);let s=this.isNearestInterpolation,c=this._plan,l=this._planTextures;this._ensureQuads(c.slides.length+c.quads.length);let u=this._uniformData,d=this._uniformStride/4,f=[0],p=0,m=this._device.createCommandEncoder(),h=this._context.getCurrentTexture(),g=h.createView(),_=this._msaaView(a,o),v=m.beginRenderPass({colorAttachments:[{view:_??g,resolveTarget:_?g:void 0,loadOp:`clear`,clearValue:[...this.clearColor,1],storeOp:_?`discard`:`store`}]}),y=(e,t)=>{f[0]=p*this._uniformStride,v.setBindGroup(0,this._uniformGroup,f),v.setBindGroup(1,this._textureGroup(e,t)),v.draw(4),p++};for(let e=0;e<c.slides.length;e++){let i=c.slides[e],f=i.displayColorLut,m=i.rgbWindow;v.setPipeline(m?this._windowPipeline(!!f):f?this._lutPipeline:this._pipeline),f&&v.setBindGroup(2,this._luts.group(f));let h=i.screenRectForSlide(t),g=p*d;We(h.x,h.y,h.width,h.height,a,o,u,g)&&(u.set(ti,g+4),ni(u,g,i.opacity,!0,!1,!1),u.set(i.backgroundColor,g+12),u[g+20]=0,y(n));let _=i.channelBlend===`additive`?2:1;for(let t=c.slideStart[e];t<c.slideEnd[e];t++){let e=c.quadUpload[t],f=e<0?null:l[e],h=c.quadFallback[t];if(!f&&(h||e>=0))continue;let v=c.quads[t];g=p*d,We(v.screenX,v.screenY,v.screenWidth,v.screenHeight,a,o,u,g)&&(Ae(v,u,g+4),ni(u,g,i.opacity,!f,!h&&i.showTileGrid,s||f?.nearest===!0),u.set(i.placeholderColor,g+12),u.set(i.gridColor,g+16),u[g+20]=f?.labels?_:0,m&&u.set(f?.fused===void 0?m:r,g+24),f?y(f.texture,f.labels):y(n))}}p>0&&this._uniformBuffer&&this._device.queue.writeBuffer(this._uniformBuffer,0,u,0,p*d),this._drawOverlay(v,a,o,i);let b=this._sceneCapture.handle(this._device,m,v,h,this._format,this._sampleCount);this.overlayDraw&&this.overlayDraw({handle:b,bounds:{x:0,y:0,width:a,height:o},dpr:i,settled:!0}),b.pass.end(),this._device.queue.submit([m.finish()])}_clearLuts(){this._luts.clear()}_windowPipeline(e){let t=this._device;return this._windowPipelines[+!!e]??=t.createRenderPipeline(H(t,{module:t.createShaderModule({code:Qr(e,!0)}),bindGroupLayouts:[this._uniformLayout,this._textureLayout,...e?[this._lutLayout]:[]],format:this._format,msaaCount:this._sampleCount})),this._windowPipelines[+!!e]}_msaaView(e,t){if(this._sampleCount===1)return null;let n=this._msaaTexture;return n&&n.width===e&&n.height===t||(n?.destroy(),n=this._msaaTexture=this._device.createTexture({size:[e,t],format:this._format,sampleCount:this._sampleCount,usage:GPUTextureUsage.RENDER_ATTACHMENT})),n.createView()}destroy(){this._budget.clear(),this._msaaTexture?.destroy(),this._msaaTexture=null,this._sceneCapture.destroy(),this._textures.clear(),this._fuser.destroy(),this._gutter.destroy(),this._luts.clear(),this._lines.destroy(),this._font.destroy(),this._uniformBuffer?.destroy(),this._uniformBuffer=null,this._placeholderTexture&&=(this._placeholderTexture.destroy(),null),this._device.destroy()}_ensureQuads(e){let t=this._uniformData.length/(this._uniformStride/4);if(e<=t&&this._uniformBuffer)return;let n=Math.max(e,t*2);this._uniformBuffer?.destroy(),this._uniformBuffer=this._device.createBuffer({size:n*this._uniformStride,usage:GPUBufferUsage.UNIFORM|GPUBufferUsage.COPY_DST}),this._uniformData=new Float32Array(n*this._uniformStride/4),this._uniformGroup=this._device.createBindGroup({layout:this._uniformLayout,entries:[{binding:0,resource:{buffer:this._uniformBuffer,size:$r}},{binding:1,resource:this._sampler},{binding:2,resource:this._nearestSampler}]})}_textureGroup(e,t){let n=this._textureGroups.get(e);if(!n){let r=e.createView();n=this._device.createBindGroup({layout:this._textureLayout,entries:[{binding:0,resource:r},{binding:1,resource:t?t.createView():r}]}),this._textureGroups.set(e,n)}return n}},ii={kind:`webgpu`,create:(e,{antialias:t,maxRawPoolBytes:n,maxTileTextureBytes:r})=>ri.create(e,{antialias:t,maxRawPoolBytes:n,maxTileTextureBytes:r})},ai=(e,t)=>y([ii],e,t);export{Zr as i,ii as n,ri as r,ai as t};