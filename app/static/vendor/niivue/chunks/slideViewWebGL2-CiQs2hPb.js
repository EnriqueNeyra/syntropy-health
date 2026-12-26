import{$n as e,$t as t,A as n,An as r,B as i,Bi as a,C as o,Ci as s,Ct as c,D as l,Dt as u,E as d,Et as f,F as p,H as m,Hi as h,I as g,In as _,J as v,Jt as y,K as b,L as x,Li as S,M as C,Mi as w,Mn as T,Mt as E,N as ee,Nn as te,O as ne,On as re,Ot as ie,P as ae,Pi as oe,Pn as se,Qn as ce,Qt as le,R as ue,Ri as de,S as fe,St as pe,T as D,Ti as me,Ut as he,V as ge,Vi as _e,W as ve,Wt as ye,X as be,Xr as xe,Y as Se,_ as Ce,_t as we,a as Te,ar as Ee,b as De,bn as Oe,bt as ke,c as Ae,d as je,dn as Me,en as Ne,er as Pe,f as O,g as Fe,gi as Ie,hi as Le,i as Re,in as ze,ir as Be,j as Ve,ji as He,jn as Ue,jr as We,k as Ge,l as Ke,m as qe,nn as Je,nr as Ye,o as Xe,p as Ze,rn as Qe,rr as $e,s as et,st as tt,tn as nt,tr as rt,u as it,v as at,vt as ot,w as st,x as ct,xt as lt,y as ut,z as dt,zi as ft}from"./core-p0jH5Uv8.js";import{_ as pt,d as mt,m as ht,t as gt,v as _t}from"./fonts-CCe63nPV.js";var vt=`#version 300 es
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;function k(e,t,n,r=n){e.texParameteri(t,e.TEXTURE_MIN_FILTER,n),e.texParameteri(t,e.TEXTURE_MAG_FILTER,r),e.texParameteri(t,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(t,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),t===e.TEXTURE_3D&&e.texParameteri(t,e.TEXTURE_WRAP_R,e.CLAMP_TO_EDGE)}function A(e){e.blendFuncSeparate(e.SRC_ALPHA,e.ONE_MINUS_SRC_ALPHA,e.ONE,e.ONE_MINUS_SRC_ALPHA)}function yt(e){let t=e.createVertexArray();if(!t)throw Error(`Failed to create unit quad VAO`);let n=e.createBuffer();if(!n)throw e.deleteVertexArray(t),Error(`Failed to create unit quad buffer`);return e.bindVertexArray(t),e.bindBuffer(e.ARRAY_BUFFER,n),e.bufferData(e.ARRAY_BUFFER,new Float32Array([0,0,0,1,0,0,0,1,0,1,1,0]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,3,e.FLOAT,!1,0,0),e.bindVertexArray(null),{vao:t,vbo:n}}function j(e,t,n,...r){t&&e.deleteProgram(t.program),e.deleteVertexArray(n);for(let t of r)e.deleteBuffer(t)}function bt(e,t){let n=e.createVertexArray(),r=e.createBuffer(),i=e.createBuffer();if(!n||!r||!i)throw Error(`Failed to create indexed geometry`);e.bindVertexArray(n),e.bindBuffer(e.ARRAY_BUFFER,r);let a=t.reduce((e,t)=>e+t,0)*4,o=0;return t.forEach((t,n)=>{e.enableVertexAttribArray(n),e.vertexAttribPointer(n,t,e.FLOAT,!1,a,o),o+=t*4}),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,i),e.bindVertexArray(null),{vao:n,vbo:r,ibo:i}}function xt(e,t,n,r){e.bindBuffer(e.ARRAY_BUFFER,t.vbo),e.bufferData(e.ARRAY_BUFFER,n,e.DYNAMIC_DRAW),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,t.ibo),e.bufferData(e.ELEMENT_ARRAY_BUFFER,r,e.DYNAMIC_DRAW)}function M(e,t=!1){let n={fbo:e.getParameter(e.FRAMEBUFFER_BINDING),viewport:e.getParameter(e.VIEWPORT),program:e.getParameter(e.CURRENT_PROGRAM),vao:e.getParameter(e.VERTEX_ARRAY_BINDING),activeTexture:e.getParameter(e.ACTIVE_TEXTURE),blend:e.isEnabled(e.BLEND),depthTest:e.isEnabled(e.DEPTH_TEST),cull:e.isEnabled(e.CULL_FACE),scissor:e.isEnabled(e.SCISSOR_TEST)};return t&&(n.depthMask=e.getParameter(e.DEPTH_WRITEMASK),n.depthFunc=e.getParameter(e.DEPTH_FUNC)),n}function N(e,t){e.disable(e.BLEND),e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE),e.disable(e.SCISSOR_TEST),t!==void 0&&e.bindVertexArray(t)}function P(e,t,n=!1){e.bindFramebuffer(e.FRAMEBUFFER,t.fbo),e.viewport(t.viewport[0]??0,t.viewport[1]??0,t.viewport[2]??0,t.viewport[3]??0),e.useProgram(t.program),e.bindVertexArray(t.vao),t.blend?e.enable(e.BLEND):e.disable(e.BLEND),t.depthTest?e.enable(e.DEPTH_TEST):e.disable(e.DEPTH_TEST),t.cull?e.enable(e.CULL_FACE):e.disable(e.CULL_FACE),t.scissor?e.enable(e.SCISSOR_TEST):e.disable(e.SCISSOR_TEST),t.depthMask!==void 0&&e.depthMask(t.depthMask),t.depthFunc!==void 0&&e.depthFunc(t.depthFunc),n&&A(e),e.activeTexture(t.activeTexture)}var St=class{constructor(){this._cache=new Se}bind(e,t){e.activeTexture(e.TEXTURE1);let n=t?this._cache.getOrCreate(t,t=>{let n=e.createTexture();if(!n)return null;e.bindTexture(e.TEXTURE_3D,n),k(e,e.TEXTURE_3D,e.LINEAR);let r=t.size;return e.texImage3D(e.TEXTURE_3D,0,e.RGBA8,r,r,r,0,e.RGBA,e.UNSIGNED_BYTE,t.data),n},t=>e.deleteTexture(t)):null;e.bindTexture(e.TEXTURE_3D,n),e.activeTexture(e.TEXTURE0)}clear(e){this._cache.clear(t=>e?.deleteTexture(t))}},Ct=class extends v{constructor(...e){super(...e),this._panels=new mt,this._glyphs=new ht,this._atlas=null}async init(e,t){let n=await this.loadFontAtlas(t,We);n&&(this._atlas=n.atlas,this.isReady=!0)}resize(e,t,n,r=1,i=.4,a=13){this.resizeFont(t,n,r,i,a)}draw(e,t){if(!this.isReady||!this._atlas||t.length===0)return;let n=this._width,r=this._height;this._panels.draw(e,Oe(t),n,r);let{glyphs:i,count:a}=this.packGlyphs(t);this._glyphs.draw(e,this._atlas,i,a,n,r)}destroy(){this._panels.destroy(),this._glyphs.destroy(),this._atlas=null,this.resetFontState()}},F=(e,t,n)=>{let r=e.createShader(e.VERTEX_SHADER);if(!r)throw Error(`Vertex shader creation failed`);e.shaderSource(r,t),e.compileShader(r);let i=e.createShader(e.FRAGMENT_SHADER);if(!i)throw e.deleteShader(r),Error(`Fragment shader creation failed`);e.shaderSource(i,n),e.compileShader(i);let a=e.createProgram();if(!a)throw e.deleteShader(r),e.deleteShader(i),Error(`Program creation failed`);return e.attachShader(a,r),e.attachShader(a,i),e.linkProgram(a),{program:a,vs:r,fs:i}},I=(e,{program:t,vs:n,fs:r})=>{if(!e.getProgramParameter(t,e.LINK_STATUS))throw h.error(`Shader link error:`,e.getProgramInfoLog(t)),e.getShaderParameter(n,e.COMPILE_STATUS)||h.error(`Vertex shader compilation error:`,e.getShaderInfoLog(n)),e.getShaderParameter(r,e.COMPILE_STATUS)||h.error(`Fragment shader compilation error:`,e.getShaderInfoLog(r)),e.deleteProgram(t),e.deleteShader(n),e.deleteShader(r),Error(`Shader failed to link, see console for log`);return e.deleteShader(n),e.deleteShader(r),t};function L(e,t,n){return I(e,F(e,t,n))}function wt(e,t,n){let r=e.getExtension(`KHR_parallel_shader_compile`),i=F(e,t,n);return{program:i.program,poll:()=>{if(!r||e.getProgramParameter(i.program,r.COMPLETION_STATUS_KHR))try{return new R(e,t,n,I(e,i))}catch{return null}}}}var R=class{constructor(e,t,n,r){this.program=r??I(e,F(e,t,n)),this.uniforms={},this.isMatcap=void 0,this.isCrosscut=void 0;let i=/uniform[^;]+[ ](\w+);/g,a=/uniform[^;]+[ ](\w+);/,o=t.match(i),s=n.match(i);o&&o.forEach(e=>{let t=e.match(a)?.[1];t&&(this.uniforms[t]=null)}),s&&s.forEach(e=>{let t=e.match(a)?.[1];t&&(this.uniforms[t]=null)});for(let t in this.uniforms)this.uniforms[t]=e.getUniformLocation(this.program,t)}use(e){e.useProgram(this.program)}},Tt=`#version 300 es
layout(location=0) in vec2 corner;
uniform vec4 rect; // clip-space x0, y0, x1, y1
uniform vec4 uvRect; // u0, v0 (top), u1, v1 (bottom)

out vec2 uv;
out vec2 local;

void main(void) {
  bvec2 c = bvec2(corner);
  gl_Position = vec4(mix(rect.xy, rect.zw, c), 0.0, 1.0);
  uv = mix(uvRect.xy, uvRect.zw, c);
  local = corner;
}
`,Et=(e,t=!1)=>`#version 300 es
precision highp float;

uniform sampler2D slideTexture;
${ve}
${m(e)}
${b(t)}
uniform float opacity;
uniform int isPlaceholder;
uniform int showGrid;
uniform int isNearest;
uniform vec4 placeholderColor;
uniform vec4 gridColor;

in vec2 uv;
in vec2 local;
out vec4 color;

void main(void) {
  vec4 base = placeholderColor;
  if (isPlaceholder != 1) {
    // Tile textures carry a 1-texel gutter (slide/tileGutter.ts): sample the interior.
    vec2 size = vec2(textureSize(slideTexture, 0));
    vec2 texel = uv * (size - 2.0) + 1.0;
    // Nearest skips the gutter copies, yet an edge sample (uv at 0 or 1, or
    // past it under MSAA) would read the gutter: clamp to the edge texels.
    if (isNearest == 1) texel = clamp(texel, vec2(1.5), size - 1.5);
    base = texture(slideTexture, texel / size);
    base.rgb = blendLabel(base.rgb, texel, ivec2(size));
    base.rgb = applyColorLut(applyRgbWindow(base.rgb));
  }
  base.a *= opacity;
  if (showGrid == 1) {
    // Quad-local: a cropped or flipped tile's grid still runs along its edges.
    float edge = min(min(local.x, 1.0 - local.x), min(local.y, 1.0 - local.y));
    float border = 1.0 - smoothstep(0.0, 0.018, edge);
    base = mix(base, vec4(gridColor.rgb, max(base.a, gridColor.a)), border * gridColor.a);
  }
  color = base;
}
`,Dt=`#version 300 es
void main() {
  // One triangle over the viewport.
  gl_Position = vec4(float((gl_VertexID & 1) << 2) - 1.0, float((gl_VertexID & 2) << 1) - 1.0, 0.0, 1.0);
}`,Ot=e=>`#version 300 es
precision highp float;
precision highp int;
uniform highp ${e} raw;
uniform highp sampler2D lut;
// fuseUniforms, all times scale: calMin head, width, LUT row, invert; then the calMin remainder
uniform vec4 window;
uniform float calMinRest;
uniform float scale;
out vec4 color;
void main() {
  float v = float(texelFetch(raw, ivec2(gl_FragCoord.xy) - 1, 0).r);
  // max() keeps the compiler from folding the two uniforms into one float32 calMin.
  // Scaled as the uniforms (fuseUniforms); a sample far outside the window
  // may reach +-Infinity, which still lands on level 255 or 0.
  float d = max(v * scale - window.x, -3.4e38) - calMinRest;
  float n = d * 255.0;
  float w = window.y;
  // Math.round(n / w): floor(x + 0.5), then undo a division rounded across a tie.
  float g = floor(n / w + 0.5);
  if ((g - 0.5) * w > n) g -= 1.0;
  else if ((g + 0.5) * w <= n) g += 1.0;
  // NaN fails the test: level 0, as fuseSamples (clamp(NaN) is undefined).
  g = n > 0.0 ? min(g, 255.0) : 0.0;
  if (window.w > 0.5) g = 255.0 - g;
  color = vec4(texelFetch(lut, ivec2(int(g), int(window.z)), 0).rgb, 1.0);
}`,kt=e=>`#version 300 es
precision highp float;
precision highp int;
uniform highp ${e} raw;
uniform highp usampler2D table;
// labelUniforms: selected ID, scale of the others in 256ths, table size, table width
uniform uvec4 label;
out vec4 color;
uvec3 labelColor(uint h) {
  h ^= h >> 16u;
  h *= 0x7feb352du;
  h ^= h >> 15u;
  h *= 0x846ca68bu;
  h ^= h >> 16u;
  return 64u + (((uvec3(h, h >> 8u, h >> 16u) & 255u) * 3u) >> 2u);
}
void main() {
  float v = float(texelFetch(raw, ivec2(gl_FragCoord.xy) - 1, 0).r);
  // uint() of NaN or a negative is undefined: 0, as labelId.
  uint id = v > 0.0 ? uint(v) : 0u;
  uvec3 c = id < label.z ? texelFetch(table, ivec2(id % label.w, id / label.w), 0).rgb : labelColor(id);
  c = (c * (id == label.x ? 256u : label.y)) >> 8u;
  color = vec4(vec3(c) / 255.0, 1.0);
}`,At={u8:`usampler2D`,u16:`usampler2D`,i16:`isampler2D`,f32:`sampler2D`},jt=class extends ge{constructor(...e){super(...e),this.gl=null,this._shaders=/* @__PURE__ */ new Map,this._fb=null,this._vao=null,this._maxTextureVal=0}_destroyRaw(e){this.gl?.deleteTexture(e.texture)}_destroyTable(e){this.gl?.deleteTexture(e)}_maxTexture(){let e=this.gl;return this._maxTextureVal||=e.getParameter(e.MAX_TEXTURE_SIZE),this._maxTextureVal}_flushJobs(e){let t=this.gl,n={fb:t.getParameter(t.DRAW_FRAMEBUFFER_BINDING),viewport:t.getParameter(t.VIEWPORT),clear:t.getParameter(t.COLOR_CLEAR_VALUE),program:t.getParameter(t.CURRENT_PROGRAM),vao:t.getParameter(t.VERTEX_ARRAY_BINDING),active:t.getParameter(t.ACTIVE_TEXTURE),align:t.getParameter(t.UNPACK_ALIGNMENT),flipY:t.getParameter(t.UNPACK_FLIP_Y_WEBGL),eqRgb:t.getParameter(t.BLEND_EQUATION_RGB),eqAlpha:t.getParameter(t.BLEND_EQUATION_ALPHA),srcRgb:t.getParameter(t.BLEND_SRC_RGB),dstRgb:t.getParameter(t.BLEND_DST_RGB),srcAlpha:t.getParameter(t.BLEND_SRC_ALPHA),dstAlpha:t.getParameter(t.BLEND_DST_ALPHA),caps:[t.BLEND,t.SCISSOR_TEST,t.DEPTH_TEST,t.CULL_FACE].map(e=>[e,t.isEnabled(e)])};t.activeTexture(t.TEXTURE1);let r=t.getParameter(t.TEXTURE_BINDING_2D);this._syncLut(t);let i=e.some(e=>e.plan.labels.length>0),a=null;i&&(t.activeTexture(t.TEXTURE2),a=t.getParameter(t.TEXTURE_BINDING_2D)),t.activeTexture(t.TEXTURE0);let o=t.getParameter(t.TEXTURE_BINDING_2D);this._fb??=t.createFramebuffer(),this._vao??=t.createVertexArray(),t.bindFramebuffer(t.DRAW_FRAMEBUFFER,this._fb),t.bindVertexArray(this._vao),t.disable(t.SCISSOR_TEST),t.disable(t.DEPTH_TEST),t.disable(t.CULL_FACE),t.enable(t.BLEND),t.blendFunc(t.ONE,t.ONE),t.clearColor(0,0,0,1),t.pixelStorei(t.UNPACK_ALIGNMENT,1),t.pixelStorei(t.UNPACK_FLIP_Y_WEBGL,!1),Ue(e,this._pool,(e,n)=>this._upload(t,e,n),({target:e,plan:n},r,i)=>{let a=n=>{t.framebufferTexture2D(t.DRAW_FRAMEBUFFER,t.COLOR_ATTACHMENT0,t.TEXTURE_2D,n,0),t.viewport(0,0,e.width+2,e.height+2),t.clear(t.COLOR_BUFFER_BIT),t.viewport(1,1,e.width,e.height)};a(e.texture),t.blendEquation(n.additive?t.FUNC_ADD:t.MAX);for(let[e,i]of r){let r=this._shader(t,i.format);r.use(t);let a=T(e,this._luts.row(e.colormap),n.invert);t.uniform4f(r.uniforms.window??null,a[0],a[1],a[2],a[3]),t.uniform1f(r.uniforms.calMinRest??null,a[4]),t.uniform1f(r.uniforms.scale??null,a[5]),t.bindTexture(t.TEXTURE_2D,i.texture),t.drawArrays(t.TRIANGLES,0,3)}e.labels&&a(e.labels);for(let[e,n]of i){let r=this._shader(t,n.format,!0);r.use(t);let[i,a,o,s]=te(e);t.uniform4ui(r.uniforms.label??null,i,a,o,s),t.activeTexture(t.TEXTURE2),t.bindTexture(t.TEXTURE_2D,this._table(t,e.table)),t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_2D,n.texture),t.drawArrays(t.TRIANGLES,0,3)}}),t.framebufferTexture2D(t.DRAW_FRAMEBUFFER,t.COLOR_ATTACHMENT0,t.TEXTURE_2D,null,0),t.bindFramebuffer(t.DRAW_FRAMEBUFFER,n.fb);let[s,c,l,u]=n.viewport;t.viewport(s,c,l,u);let[d,f,p,m]=n.clear;t.clearColor(d,f,p,m),t.useProgram(n.program),t.bindVertexArray(n.vao),t.pixelStorei(t.UNPACK_ALIGNMENT,n.align),t.pixelStorei(t.UNPACK_FLIP_Y_WEBGL,n.flipY),t.blendEquationSeparate(n.eqRgb,n.eqAlpha),t.blendFuncSeparate(n.srcRgb,n.dstRgb,n.srcAlpha,n.dstAlpha);for(let[e,r]of n.caps)r?t.enable(e):t.disable(e);t.bindTexture(t.TEXTURE_2D,o),i&&(t.activeTexture(t.TEXTURE2),t.bindTexture(t.TEXTURE_2D,a)),t.activeTexture(t.TEXTURE1),t.bindTexture(t.TEXTURE_2D,r),t.activeTexture(n.active)}_syncLut(e){this._lutVersion!==this._luts.version&&(e.deleteTexture(this._lutTexture),this._lutTexture=e.createTexture(),e.bindTexture(e.TEXTURE_2D,this._lutTexture),k(e,e.TEXTURE_2D,e.NEAREST),e.texImage2D(e.TEXTURE_2D,0,e.RGBA8,256,this._luts.rows,0,e.RGBA,e.UNSIGNED_BYTE,this._luts.data),this._lutVersion=this._luts.version),e.bindTexture(e.TEXTURE_2D,this._lutTexture)}_shader(e,t,n=!1){let r=At[t],i=n?`label ${r}`:r,a=this._shaders.get(i);return a||(a=new R(e,Dt,n?kt(r):Ot(r)),a.use(e),e.uniform1i(a.uniforms.raw??null,0),e.uniform1i(a.uniforms.lut??null,1),e.uniform1i(a.uniforms.table??null,2),this._shaders.set(i,a)),a}_table(e,t){let n=this._tables.get(t);if(n===void 0){n=e.createTexture(),e.bindTexture(e.TEXTURE_2D,n);let r=t.colors.length/t.width;e.texStorage2D(e.TEXTURE_2D,1,e.RGBA8UI,t.width,r),k(e,e.TEXTURE_2D,e.NEAREST),e.texSubImage2D(e.TEXTURE_2D,0,0,0,t.width,r,e.RGBA_INTEGER,e.UNSIGNED_BYTE,new Uint8Array(t.colors.buffer)),this._tables.set(t,n)}return n}_upload(e,t,n){let r=se(t.samples),[i,a,o]={u8:[e.R8UI,e.RED_INTEGER,e.UNSIGNED_BYTE],u16:[e.R16UI,e.RED_INTEGER,e.UNSIGNED_SHORT],i16:[e.R16I,e.RED_INTEGER,e.SHORT],f32:[e.R32F,e.RED,e.FLOAT]}[r],s=t.width*t.height,c=e.createTexture();return e.bindTexture(e.TEXTURE_2D,c),e.texStorage2D(e.TEXTURE_2D,1,i,t.width,t.height),k(e,e.TEXTURE_2D,e.NEAREST),e.texSubImage2D(e.TEXTURE_2D,0,0,0,t.width,t.height,a,o,t.samples.subarray(n*s,(n+1)*s)),{texture:c,format:r}}destroy(){let e=this.gl;this.clear();for(let t of this._shaders.values())e?.deleteProgram(t.program);this._shaders.clear(),e?.deleteTexture(this._lutTexture),e?.deleteFramebuffer(this._fb),e?.deleteVertexArray(this._vao),this._lutTexture=null,this._lutVersion=-1,this._maxTextureVal=0,this._fb=null,this._vao=null}},Mt=class extends _{constructor(...e){super(...e),this.gl=null,this._fb=null,this._scratch=null,this._scratchSize=0}create(e,t,{slide:n,level:r,col:i,row:a}){let o=this.gl,s={texture:o.createTexture(),width:e,height:t,slide:n,level:r,col:i,row:a};return o.bindTexture(o.TEXTURE_2D,s.texture),o.texStorage2D(o.TEXTURE_2D,1,o.RGBA8,e+2,t+2),k(o,o.TEXTURE_2D,o.LINEAR),s}_maxTexture(){let e=this.gl;return e.getParameter(e.MAX_TEXTURE_SIZE)}_writeSource(e,t,n,r){let i=this.gl;i.pixelStorei(i.UNPACK_FLIP_Y_WEBGL,!1),i.texSubImage2D(i.TEXTURE_2D,0,1,1,n,r,i.RGBA,i.UNSIGNED_BYTE,t)}_copy(e){let t=this.gl,n=0;for(let[t,r]of e)t||(n=Math.max(n,r.width+2,r.height+2));n>this._scratchSize&&(t.deleteTexture(this._scratch),this._scratch=t.createTexture(),t.bindTexture(t.TEXTURE_2D,this._scratch),t.texStorage2D(t.TEXTURE_2D,1,t.RGBA8,n,n),this._scratchSize=n);let r=this._scratch,i=t.getParameter(t.READ_FRAMEBUFFER_BINDING);this._fb??=t.createFramebuffer(),t.bindFramebuffer(t.READ_FRAMEBUFFER,this._fb);let a=null,o=null,s=(e,n,r)=>{e!==a&&t.framebufferTexture2D(t.READ_FRAMEBUFFER,t.COLOR_ATTACHMENT0,t.TEXTURE_2D,e,0),a=e,t.bindTexture(t.TEXTURE_2D,n),t.copyTexSubImage2D(t.TEXTURE_2D,0,r.x,r.y,r.srcX,r.srcY,r.width,r.height)};for(let[t,n,i]of e){if(!t&&n!==o){let{width:e,height:t}=n;s(n.texture,r,{x:0,y:0,srcX:0,srcY:0,width:e+2,height:t+2}),o=n}s(t?.texture??r,n.texture,i)}t.framebufferTexture2D(t.READ_FRAMEBUFFER,t.COLOR_ATTACHMENT0,t.TEXTURE_2D,null,0),t.bindFramebuffer(t.READ_FRAMEBUFFER,i)}destroy(){super.destroy(),this.gl?.deleteTexture(this._scratch),this.gl?.deleteFramebuffer(this._fb),this._scratch=null,this._fb=null,this._scratchSize=0}},Nt=class extends be{constructor(e={}){super(new Mt,e=>new jt(e),e=>{this._gl?.deleteTexture(e.texture),e.labels&&this._gl?.deleteTexture(e.labels)},e),this._isReady=!1,this._shaders=[null,null,null,null],this._vao=null,this._vertexBuffer=null,this._placeholderTexture=null,this._gl=null,this._luts=new St,this._nearestSampler=null,this._lines=new _t,this._font=new Ct,this._ndc=/* @__PURE__ */ new Float32Array(4),this._uv=/* @__PURE__ */ new Float32Array(4)}get isReady(){return this._isReady}init(e){if(!this._isReady){this._gl=e,this._gutter.gl=e,this._fuser.gl=e,this._nearestSampler=e.createSampler();for(let t of[e.TEXTURE_MIN_FILTER,e.TEXTURE_MAG_FILTER])e.samplerParameteri(this._nearestSampler,t,e.NEAREST);for(let t of[e.TEXTURE_WRAP_S,e.TEXTURE_WRAP_T])e.samplerParameteri(this._nearestSampler,t,e.CLAMP_TO_EDGE);if(this._font.init(e,gt),this._shader(e,0),this._shader(e,1),this._vao=e.createVertexArray(),!this._vao)throw Error(`Failed to create slide VAO`);if(this._vertexBuffer=e.createBuffer(),!this._vertexBuffer)throw Error(`Failed to create slide buffer`);if(e.bindVertexArray(this._vao),e.bindBuffer(e.ARRAY_BUFFER,this._vertexBuffer),e.bufferData(e.ARRAY_BUFFER,new Float32Array([0,0,1,0,0,1,1,1]),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,2,e.FLOAT,!1,0,0),e.bindVertexArray(null),this._placeholderTexture=e.createTexture(),!this._placeholderTexture)throw Error(`Failed to create slide placeholder texture`);e.bindTexture(e.TEXTURE_2D,this._placeholderTexture),k(e,e.TEXTURE_2D,e.LINEAR),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,new Uint8Array([255,255,255,255])),e.bindTexture(e.TEXTURE_2D,null),this._isReady=!0}}render(e,t){this._budget.sync(e);let n=this._gl,i=this._placeholderTexture;if(!n||!this._vao||!i)return;let[a,o,s]=this._prepareFrame(e,t,()=>n.activeTexture(n.TEXTURE0)),c=this.isNearestInterpolation,l=this._plan,u=this._planTextures;n.viewport(0,0,o,s),n.clearColor(...this.clearColor,1),n.clear(n.COLOR_BUFFER_BIT),n.bindVertexArray(this._vao),n.disable(n.DEPTH_TEST),n.disable(n.CULL_FACE),n.enable(n.BLEND),n.blendFuncSeparate(n.SRC_ALPHA,n.ONE_MINUS_SRC_ALPHA,n.ONE,n.ONE_MINUS_SRC_ALPHA);let d=this._ndc,f=this._uv,p;for(let e=0;e<l.slides.length;e++){let a=l.slides[e],m=this.useShader(n,a).uniforms,h=a.rgbWindow;n.uniform1f(m.opacity,a.opacity);let g=a.screenRectForSlide(t);Qe(g.x,g.y,g.width,g.height,o,s,d,0)&&(n.uniform4fv(m.rect,d),n.uniform4f(m.uvRect,0,0,1,1),n.uniform4fv(m.placeholderColor,a.backgroundColor),n.uniform1i(m.isPlaceholder,1),n.uniform1i(m.showGrid,0),n.bindTexture(n.TEXTURE_2D,i),n.drawArrays(n.TRIANGLE_STRIP,0,4)),n.uniform4fv(m.placeholderColor,a.placeholderColor),n.uniform4fv(m.gridColor,a.gridColor);let _=a.channelBlend===`additive`?2:1,v=null,y=-1,b=null;for(let t=l.slideStart[e];t<l.slideEnd[e];t++){let e=l.quadUpload[t],g=e<0?null:u[e],x=l.quadFallback[t];if(!g&&(x||e>=0))continue;let S=l.quads[t];if(!Qe(S.screenX,S.screenY,S.screenWidth,S.screenHeight,o,s,d,0))continue;if(ze(S,f,0),h){let e=g?.fused===void 0?h:r;e!==b&&(b=e,n.uniform4fv(m.rgbScale??null,e,0,4),n.uniform4fv(m.rgbOffset??null,e,4,4))}let C=g?.labels?_:0;C!==y&&(y=C,n.uniform1i(m.labelBlend,C)),g?.labels&&(n.activeTexture(n.TEXTURE2),p===void 0&&(p=n.getParameter(n.TEXTURE_BINDING_2D)),n.bindTexture(n.TEXTURE_2D,g.labels),n.activeTexture(n.TEXTURE0));let w=c||g?.nearest===!0;w!==v&&(v=w,n.uniform1i(m.isNearest,+!!w),n.bindSampler(0,w?this._nearestSampler:null)),n.uniform4fv(m.rect,d),n.uniform4fv(m.uvRect,f),n.uniform1i(m.isPlaceholder,+!g),n.uniform1i(m.showGrid,!x&&a.showTileGrid?1:0),n.bindTexture(n.TEXTURE_2D,g?g.texture:i),n.drawArrays(n.TRIANGLE_STRIP,0,4)}}p!==void 0&&(n.activeTexture(n.TEXTURE2),n.bindTexture(n.TEXTURE_2D,p),n.activeTexture(n.TEXTURE0)),n.bindSampler(0,null),this._drawOverlay(n,o,s,a),this.overlayDraw&&this.overlayDraw({handle:{backend:`webgl2`,gl:n},bounds:{x:0,y:0,width:o,height:s},dpr:a,settled:!0}),n.bindVertexArray(null),n.bindTexture(n.TEXTURE_2D,null),this._luts.bind(n,null),n.enable(n.CULL_FACE),n.enable(n.DEPTH_TEST)}_clearLuts(){this._luts.clear(this._gl)}_shader(e,t){let n=this._shaders[t];return n||(n=new R(e,Tt,Et(!!(t&1),!!(t&2))),n.use(e),e.uniform1i(n.uniforms.slideTexture,0),e.uniform1i(n.uniforms.colorLut??null,1),e.uniform1i(n.uniforms.labelTexture??null,2),this._shaders[t]=n),n}useShader(e,t){let n=t.displayColorLut,r=this._shader(e,+!!n|(t.rgbWindow?2:0));return r.use(e),n&&this._luts.bind(e,n),r}destroy(){this._budget.clear(),this._textures.clear(),this._fuser.destroy(),this._luts.clear(this._gl),this._lines.destroy(),this._font.destroy(),this._gutter.destroy();let e=this._gl;if(e){this._placeholderTexture&&e.deleteTexture(this._placeholderTexture),this._vertexBuffer&&e.deleteBuffer(this._vertexBuffer),this._vao&&e.deleteVertexArray(this._vao),e.deleteSampler(this._nearestSampler);for(let t of this._shaders)t&&e.deleteProgram(t.program)}this._nearestSampler=null,this._placeholderTexture=null,this._vertexBuffer=null,this._vao=null,this._shaders.fill(null),this._gl=null,this._isReady=!1}_drawOverlay(e,t,n,r){if(!this.overlay||!this._font.isReady)return;this._font.resize(e,t,n,r);let{lines:i,labels:a}=Me(this.overlay,this._font,pt,r,t,n);this._lines.draw(e,i,t,n),this._font.draw(e,a),e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE)}},Pt=class{constructor(e){this.view=e,this._fbo=null,this._colorRbo=null,this._depthRbo=null,this._fboW=0,this._fboH=0,this._guard=new l(e,()=>!e.isBusy&&e.fontRenderer.isReady,`renderAndFlush: view not ready (isBusy or font atlas not loaded)`)}get fbo(){return this._fbo}get fboW(){return this._fboW}get fboH(){return this._fboH}async renderAndFlush(){let e=this.view,t=e.gl;t&&await this._guard.run(`renderAndFlush`,()=>{e.render();let n=/* @__PURE__ */ new Uint8Array(4);t.readPixels(0,0,1,1,t.RGBA,t.UNSIGNED_BYTE,n)})}async renderAndFlushOffscreen(){let e=this.view,t=e.gl;t&&await this._guard.run(`renderAndFlushOffscreen`,()=>{let n=e.boundsWidth,r=e.boundsHeight;this._ensureFbo(t,n,r);let i=this._fbo;if(!i)return;let a=t,o=t.bindFramebuffer.bind(t);a.bindFramebuffer=(e,t)=>o(e,t===null?i:t);try{t.bindFramebuffer(t.FRAMEBUFFER,null),e.render();let n=/* @__PURE__ */ new Uint8Array(4);t.readPixels(0,0,1,1,t.RGBA,t.UNSIGNED_BYTE,n)}finally{a.bindFramebuffer=o,o(t.FRAMEBUFFER,null)}})}destroy(){this._guard.disposed=!0;let e=this.view.gl;e&&(this._fbo&&e.deleteFramebuffer(this._fbo),this._colorRbo&&e.deleteRenderbuffer(this._colorRbo),this._depthRbo&&e.deleteRenderbuffer(this._depthRbo)),this._fbo=null,this._colorRbo=null,this._depthRbo=null,this._fboW=0,this._fboH=0}_ensureFbo(e,t,n){if(this._fbo&&this._fboW===t&&this._fboH===n)return;this._fbo&&e.deleteFramebuffer(this._fbo),this._colorRbo&&e.deleteRenderbuffer(this._colorRbo),this._depthRbo&&e.deleteRenderbuffer(this._depthRbo),this._fbo=null,this._colorRbo=null,this._depthRbo=null;let r=e.createRenderbuffer();e.bindRenderbuffer(e.RENDERBUFFER,r),e.renderbufferStorage(e.RENDERBUFFER,e.RGBA8,t,n);let i=e.createRenderbuffer();e.bindRenderbuffer(e.RENDERBUFFER,i),e.renderbufferStorage(e.RENDERBUFFER,e.DEPTH_COMPONENT24,t,n),e.bindRenderbuffer(e.RENDERBUFFER,null);let a=e.createFramebuffer();e.bindFramebuffer(e.FRAMEBUFFER,a),e.framebufferRenderbuffer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.RENDERBUFFER,r),e.framebufferRenderbuffer(e.FRAMEBUFFER,e.DEPTH_ATTACHMENT,e.RENDERBUFFER,i);let o=e.checkFramebufferStatus(e.FRAMEBUFFER);if(e.bindFramebuffer(e.FRAMEBUFFER,null),o!==e.FRAMEBUFFER_COMPLETE)throw e.deleteFramebuffer(a),e.deleteRenderbuffer(r),e.deleteRenderbuffer(i),Error(`renderAndFlushOffscreen: FBO incomplete (status 0x${o.toString(16)}) at ${t}x${n}`);this._fbo=a,this._colorRbo=r,this._depthRbo=i,this._fboW=t,this._fboH=n}},Ft=`#version 300 es
precision highp float;
uniform mat4 mvp;
uniform vec2 tileSize;
in vec3 lineStart;
in vec3 lineEnd;
in float lineThickness;
in vec4 lineColor;
out vec4 vColor;

void main() {
  vColor = lineColor;
  vec4 a = mvp * vec4(lineStart, 1.0);
  vec4 b = mvp * vec4(lineEnd, 1.0);
  // An edge with a corner at or behind the camera is dropped.
  if (a.w <= 1e-6 || b.w <= 1e-6) {
    gl_Position = vec4(2.0, 2.0, 0.0, 1.0);
    return;
  }
  // Thickness is in pixels: expand the quad in tile pixel space.
  vec2 pa = (a.xy / a.w * 0.5 + 0.5) * tileSize;
  vec2 delta = (b.xy / b.w * 0.5 + 0.5) * tileSize - pa;
  vec2 perp = vec2(-delta.y, delta.x) / max(length(delta), 1e-6);
  float side = (gl_VertexID % 2 == 0) ? 0.5 : -0.5;
  vec2 pixelPos = pa + perp * (side * lineThickness) + (gl_VertexID >= 2 ? delta : vec2(0.0));
  gl_Position = vec4(pixelPos / tileSize * 2.0 - 1.0, 0.0, 1.0);
}
`,It=`#version 300 es
precision highp float;
in vec4 vColor;
out vec4 fragColor;

void main() {
  fragColor = vColor;
}
`,Lt=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._vao=null,this._buffer=null}init(e){if(this.isReady)return;if(this._gl=e,this._shader=new R(e,Ft,It),this._vao=e.createVertexArray(),this._buffer=e.createBuffer(),!this._vao||!this._buffer)throw Error(`Failed to create box line buffers`);e.bindVertexArray(this._vao),e.bindBuffer(e.ARRAY_BUFFER,this._buffer);let t=this._shader.program;for(let[n,r,i]of[[`lineStart`,3,0],[`lineEnd`,3,12],[`lineThickness`,1,24],[`lineColor`,4,32]]){let a=e.getAttribLocation(t,n);e.enableVertexAttribArray(a),e.vertexAttribPointer(a,r,e.FLOAT,!1,48,i),e.vertexAttribDivisor(a,1)}e.bindVertexArray(null),this.isReady=!0}draw(e,t,n,r){if(!this.isReady||!this._shader||!this._vao||n.length===0)return;let i=t.length/12;e.bindBuffer(e.ARRAY_BUFFER,this._buffer),e.bufferData(e.ARRAY_BUFFER,t,e.DYNAMIC_DRAW),this._shader.use(e);let{mvp:a,tileSize:o}=this._shader.uniforms;e.depthMask(!1),e.disable(e.DEPTH_TEST),e.enable(e.BLEND),A(e),e.enable(e.SCISSOR_TEST),e.bindVertexArray(this._vao);for(let t of n){let n=ue(t.rect,r);if(!n)continue;let[s,c,l,u]=t.rect;e.viewport(s,c,l,u),e.scissor(n[0],n[1],n[2],n[3]),e.uniformMatrix4fv(a,!1,t.mvp),e.uniform2f(o,l,u),e.drawArraysInstanced(e.TRIANGLE_STRIP,0,4,i)}e.bindVertexArray(null),e.depthMask(!0),e.enable(e.DEPTH_TEST)}destroy(){let e=this._gl;e&&(j(e,this._shader,this._vao,this._buffer),this.isReady=!1,this._shader=null,this._vao=null,this._buffer=null,this._gl=null)}},z=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
precision highp usampler2D;
precision highp sampler3D;
precision highp usampler3D;
`,Rt=vt,zt=`${z}
uniform sampler2D matTable;

vec2 tfUV(float hu, float g, vec4 tf) {
  float x = clamp((hu - tf.x) / (tf.y - tf.x), 0.0, 1.0);
  float y = sqrt(clamp(g / tf.z, 0.0, 1.0));
  return vec2(x * (${D.CINEMATIC_TF_WIDTH-1}.0 / ${D.CINEMATIC_TF_WIDTH}.0) + (0.5 / ${D.CINEMATIC_TF_WIDTH}.0), y * (${D.CINEMATIC_TF_HEIGHT-1}.0 / ${D.CINEMATIC_TF_HEIGHT}.0) + (0.5 / ${D.CINEMATIC_TF_HEIGHT}.0));
}

const uint HIDDEN_LABEL = ${D.CINEMATIC_HIDDEN_LABEL}u;

vec4 material(uint i) {
  return texelFetch(matTable, ivec2(int(i), 0), 0);
}

float labelAlpha(uint id, float hu) {
  if (id == HIDDEN_LABEL) { return 0.0; }
  vec4 ramp = material(2u * id + 1u);
  return material(2u * id).a * smoothstep(ramp.x, ramp.y, hu);
}

float classifyAlpha(uint id, float tfA, float hu, vec4 info) {
  if (info.x < 0.5) { return tfA; }
  if (id == 0u) { return tfA * info.y; }
  if (info.z > 0.0) { return tfA * material(2u * id).a; }
  return labelAlpha(id, hu);
}

float extinction(float a, float refStep) {
  return -log(1.0 - min(a, ${D.CINEMATIC_EXTINCTION_CLAMP})) / refStep;
}
`,Bt=`${z}
uniform sampler3D huTex;
uniform int layer;
out vec4 outColor;

float hu(ivec3 p, ivec3 dims) {
  return texelFetch(huTex, clamp(p, ivec3(0), dims - 1), 0).r;
}

void main() {
  ivec3 dims = textureSize(huTex, 0);
  ivec3 p = ivec3(ivec2(gl_FragCoord.xy), layer);
  vec3 g = vec3(0.0);
  for (int k = -1; k <= 1; k++) {
    for (int j = -1; j <= 1; j++) {
      float w = float((2 - abs(j)) * (2 - abs(k)));
      g.x += w * (hu(p + ivec3(1, j, k), dims) - hu(p + ivec3(-1, j, k), dims));
      g.y += w * (hu(p + ivec3(j, 1, k), dims) - hu(p + ivec3(j, -1, k), dims));
      g.z += w * (hu(p + ivec3(j, k, 1), dims) - hu(p + ivec3(j, k, -1), dims));
    }
  }
  outColor = vec4(g / 32.0, hu(p, dims));
}`,Vt=`${zt}
layout(std140) uniform ExtParams {
  mat4 gradToMM;
  vec4 tf;
  vec4 labelInfo;
} E;
uniform usampler2D tfPrefix;
uniform sampler3D gradTex;
uniform sampler2D tfColor;
uniform usampler3D matTex;
uniform int layer;
out vec4 outColor;

void main() {
  ivec3 q = ivec3(ivec2(gl_FragCoord.xy), layer);
  ivec3 dims = textureSize(gradTex, 0);
  mat3 toMM = mat3(E.gradToMM);
  bool isLabelOn = E.labelInfo.x > 0.5;
  float sigma = 0.0;
  float minHU = 1e30;
  float maxHU = -1e30;
  bool hasUnlabeled = false;
  bool hasLabel = false;
  float minRampLo = 1e30;
  for (int dz = -1; dz <= 2; dz++) {
    for (int dy = -1; dy <= 2; dy++) {
      for (int dx = -1; dx <= 2; dx++) {
        ivec3 p = clamp(2 * q + ivec3(dx, dy, dz), ivec3(0), dims - 1);
        vec4 gh = texelFetch(gradTex, p, 0);
        float hu = gh.w;
        minHU = min(minHU, hu);
        maxHU = max(maxHU, hu);
        uint id = 0u;
        if (isLabelOn) {
          id = texelFetch(matTex, p, 0).r;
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
          float g = length(toMM * gh.xyz);
          float a = textureLod(tfColor, tfUV(hu, g, E.tf), 0.0).a;
          a = classifyAlpha(id, a, hu, E.labelInfo);
          sigma += extinction(a, E.tf.w);
        }
      }
    }
  }
  float span = E.tf.y - E.tf.x;
  float invSpan = abs(span) < 1e-12 ? 0.0 : 1.0 / span;
  float t0 = clamp((minHU - E.tf.x) * invSpan, 0.0, 1.0);
  float t1 = clamp((maxHU - E.tf.x) * invSpan, 0.0, 1.0);
  int lo = clamp(int(floor(min(t0, t1) * 255.0)), 0, 255);
  int hi = clamp(int(ceil(max(t0, t1) * 255.0)), 0, 255);
  uint pHi = texelFetch(tfPrefix, ivec2(hi, 0), 0).r;
  uint pLo = lo > 0 ? texelFetch(tfPrefix, ivec2(lo - 1, 0), 0).r : 0u;
  bool hasTF = pHi > pLo;
  bool occ = isLabelOn
    ? (sigma > 0.0 ||
        (E.labelInfo.y > 0.0 && hasUnlabeled && hasTF) ||
        (hasLabel && (E.labelInfo.z > 0.0 ? hasTF : maxHU >= minRampLo)))
    : (sigma > 0.0 || hasTF);
  outColor = vec4(sigma * 0.125, occ ? 1.0 : 0.0, 0.0, 0.0);
}`,Ht=`${z}
uniform sampler3D src;
uniform int layer;
out vec4 outColor;

void main() {
  ivec3 q = ivec3(ivec2(gl_FragCoord.xy), layer);
  ivec3 srcDims = textureSize(src, 0);
  ivec3 last = srcDims - 1;
  ivec3 taps = ivec3(2) + (srcDims & ivec3(1));
  float sum = 0.0;
  float occ = 0.0;
  for (int z = 0; z < taps.z; z++) {
    for (int y = 0; y < taps.y; y++) {
      for (int x = 0; x < taps.x; x++) {
        vec2 s = texelFetch(src, min(2 * q + ivec3(x, y, z), last), 0).rg;
        sum += s.r;
        occ = max(occ, s.g);
      }
    }
  }
  outColor = vec4(sum / float(taps.x * taps.y * taps.z), occ, 0.0, 0.0);
}`;function Ut(e){return`${zt}
const int LIGHT_MODE = ${e};
layout(std140) uniform Params {
  mat4 mm2frac;
  mat4 gradToMM;
  mat4 invMVP;
  vec4 view;
  vec4 light;
  vec4 tf;
  vec4 march;
  vec4 ao;
  vec4 ext;
  vec4 clip[6];
  vec4 clipN[6];
  vec4 clipInfo;
  vec4 labelInfo;
  vec4 overlayInfo;
  vec4 lighting;
  vec4 clipColor;
} P;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
uniform sampler3D gradTex;
uniform sampler2D tfColor;
uniform sampler2D tfMat;
uniform sampler3D extTex;
uniform sampler3D overlayTex;
uniform usampler3D matTex;
layout(location = 0) out vec4 accumOut;
layout(location = 1) out float depthOut;

uint rng;

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}

float u01(uint v) {
  // 24 bits, exact in float, so the result stays below 1 (see cinematic.wgsl).
  return float(v >> 8u) * (1.0 / 16777216.0);
}

float rand() {
  rng = pcg(rng);
  return u01(rng);
}

float ign(vec2 p) {
  return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

// Extra extinction per mm that makes a cut face solid. A colormap without an
// edge alpha E is translucent, so the face would show the noisy normals of
// the tissue behind it. The ramp leaves near-empty voxels (partial volume, air
// noise) alone: solid, they would draw a dark film and halo on the cut plane.
float cutExtinction(float a) {
  return smoothstep(0.1, 0.5, a * P.lighting.z) * P.lighting.w / P.tf.w;
}

bool isVisible(vec3 p) {
  int count = int(P.clipInfo.x);
  if (count == 0) { return true; }
  bool inAll = true;
  for (int i = 0; i < count; i++) {
    inAll = inAll && (dot(P.clip[i].xyz, p) - P.clip[i].w >= 0.0);
  }
  return inAll != (P.clipInfo.y > 0.5);
}

float coneTransmittance(
  vec3 pf,
  vec3 df,
  float tanHalf,
  float maxMM,
  bool hasClip,
  float jitter,
  float k,
  float tauLimit
) {
  vec3 safeDf = vec3(
    abs(df.x) < 1e-9 ? 1e-9 : df.x,
    abs(df.y) < 1e-9 ? 1e-9 : df.y,
    abs(df.z) < 1e-9 ? 1e-9 : df.z
  );
  vec3 invDf = 1.0 / safeDf;
  vec3 ta = (vec3(0.0) - pf) * invDf;
  vec3 tb = (vec3(1.0) - pf) * invDf;
  float tEnter = max(max(min(ta.x, tb.x), min(ta.y, tb.y)), min(ta.z, tb.z));
  float tEnd = min(maxMM, min(min(max(ta.x, tb.x), max(ta.y, tb.y)), max(ta.z, tb.z)));
  float base = P.ext.x;
  float t = base * (0.5 + 0.5 * jitter);
  // Negated range check also rejects NaN (e.g. zero-gradient drawn labels in air).
  if (!(t >= tEnter && t <= tEnd)) { return 1.0; }
  float cLo = -1e30;
  float cHi = 1e30;
  bool isCutaway = P.clipInfo.y > 0.5;
  float tLimit = tEnd;
  if (hasClip) {
    int count = int(P.clipInfo.x);
    for (int i = 0; i < count; i++) {
      float f0 = dot(P.clip[i].xyz, pf) - P.clip[i].w;
      float fd = dot(P.clip[i].xyz, df);
      if (abs(fd) < 1e-8) {
        if (f0 < 0.0) { cHi = -1e30; }
        continue;
      }
      float tc = -f0 / fd;
      if (fd > 0.0) { cLo = max(cLo, tc); } else { cHi = min(cHi, tc); }
    }
    if (!isCutaway) {
      t = max(t, cLo);
      tLimit = min(tEnd, cHi);
      if (t > tLimit) { return 1.0; }
    }
  }
  float twoTan = 2.0 * tanHalf;
  float nearEnd = min(tLimit, base / max(twoTan, 1e-6));
  float dtNear = k * base;
  float tau = 0.0;
  for (int i = 0; i < 128; i++) {
    if (t > nearEnd) { break; }
    if (!hasClip || !isCutaway || t < cLo || t >= cHi) {
      tau += textureLod(extTex, pf + df * t, 0.0).r * dtNear;
      if (tau > tauLimit) { return exp(-tau); }
    }
    t += dtNear;
  }
  if (t <= tLimit) {
    float ratio = 1.0 + k * twoTan;
    float dLod = log2(ratio);
    float lod = max(0.0, log2(twoTan * t / base));
    for (int i = 0; i < 64; i++) {
      if (t > tLimit) { break; }
      float dt = k * twoTan * t;
      if (!hasClip || !isCutaway || t < cLo || t >= cHi) {
        tau += textureLod(extTex, pf + df * t, lod).r * dt;
        if (tau > tauLimit) { return exp(-tau); }
      }
      t *= ratio;
      lod += dLod;
    }
  }
  return exp(-tau);
}

uint materialId(vec3 pf, ivec3 dims, uint matSeed, uint stepIdx) {
  uint h = pcg(matSeed ^ stepIdx);
  vec3 jitter = vec3(float(h & 1023u), float((h >> 10u) & 1023u), float((h >> 20u) & 1023u)) * (1.0 / 1024.0) - 0.5;
  ivec3 v = clamp(ivec3(floor(pf * vec3(dims) + jitter)), ivec3(0), dims - 1);
  return texelFetch(matTex, v, 0).r;
}

mat3 orthoBasis(vec3 n) {
  vec3 a = abs(n.x) > 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
  vec3 t = normalize(cross(a, n));
  return mat3(t, cross(n, t), n);
}

vec3 sampleCosineHemisphere(vec3 n, vec2 u) {
  float r = sqrt(u.x);
  float phi = 6.2831853 * u.y;
  return orthoBasis(n) * vec3(r * cos(phi), r * sin(phi), sqrt(max(1.0 - r * r, 0.0)));
}

vec3 srgbToLinear(vec3 c) {
  return pow(c, vec3(2.2));
}

// Light lost to shadow and occlusion at one sample, where lit = A * AO +
// B * shadow. B is 0 on a cut face, which takes AO only.
vec3 secondaryLoss(vec3 lift, vec3 n, vec3 A, vec3 B, vec3 lightDF, bool hasClip) {
  float shadow = 1.0;
  if (P.march.z > 0.0 && any(greaterThan(B, vec3(0.0)))) {
    shadow = mix(1.0, coneTransmittance(lift, lightDF, P.light.w, 1e5, hasClip, rand(), 0.5, 6.0), P.march.z);
  }
  float occl = 1.0;
  if (P.ao.x > 0.0) {
    vec3 aoDir = sampleCosineHemisphere(n, vec2(rand(), rand()));
    vec3 aoDF = (P.mm2frac * vec4(aoDir, 0.0)).xyz;
    occl = mix(1.0, coneTransmittance(lift, aoDF, P.ext.w, P.ao.y, hasClip, rand(), 0.5, 6.0), P.ao.x);
  }
  return A * (1.0 - occl) + B * (1.0 - shadow);
}

void main() {
  vec2 res = P.view.xy;
  uvec2 gid = uvec2(gl_FragCoord.xy);
  uint frame = uint(P.march.y);
  bool isStochastic = LIGHT_MODE == 1;
  bool isDeferred = LIGHT_MODE == 2;
  rng = pcg(gid.x + pcg(gid.y + pcg(frame)));
  uint matSeed = pcg(rng ^ 0x9e3779b9u);

  float bn0 = ign(vec2(gid));
  float bn1 = ign(vec2(gid) + vec2(17.0, 31.0));
  vec2 r2f = vec2(u01(frame * 3242174889u), u01(frame * 2447445413u));
  float phi1f = u01(frame * 2654435769u);
  vec2 jitter = isDeferred ? fract(vec2(bn0, bn1) + r2f) : vec2(rand(), rand());
  // gl_FragCoord is bottom-up, so unlike WGSL there is no y flip.
  vec2 ndc = ((vec2(gid) + jitter) / res) * 2.0 - 1.0;
  // Unproject GL's NDC depth range (-1..1), whatever the projection's own
  // convention: t / |far - near| is then the window depth gl_FragDepth takes.
  vec4 nearW = P.invMVP * vec4(ndc, -1.0, 1.0);
  vec4 farW = P.invMVP * vec4(ndc, 1.0, 1.0);
  vec3 origin = nearW.xyz / nearW.w;
  vec3 farMM = farW.xyz / farW.w;
  vec3 dir = normalize(farMM - origin);
  float depthPerMM = 1.0 / max(length(farMM - origin), 1e-6);
  float depth = 1.0;

  vec3 ro = (P.mm2frac * vec4(origin, 1.0)).xyz;
  vec3 df = (P.mm2frac * vec4(dir, 0.0)).xyz;
  vec3 inv = 1.0 / df;
  vec3 ta = (vec3(0.0) - ro) * inv;
  vec3 tb = (vec3(1.0) - ro) * inv;
  float tNear = max(max(min(ta.x, tb.x), min(ta.y, tb.y)), max(min(ta.z, tb.z), 0.0));
  float tFar = min(min(max(ta.x, tb.x), max(ta.y, tb.y)), max(ta.z, tb.z));
  float rayNear = tNear;
  float rayFar = tFar;

  float clipLo = -1e30;
  float clipHi = 1e30;
  vec3 loN = vec3(0.0);
  vec3 hiN = vec3(0.0);
  for (int i = 0; i < int(P.clipInfo.x); i++) {
    float f0 = dot(P.clip[i].xyz, ro) - P.clip[i].w;
    float fd = dot(P.clip[i].xyz, df);
    if (abs(fd) < 1e-8) {
      if (f0 < 0.0) { clipHi = -1e30; }
      continue;
    }
    float tc = -f0 / fd;
    if (fd > 0.0 && tc > clipLo) { clipLo = tc; loN = P.clipN[i].xyz; }
    if (fd < 0.0 && tc < clipHi) { clipHi = tc; hiN = P.clipN[i].xyz; }
  }
  bool hasClip = P.clipInfo.x > 0.5;
  bool isCutaway = P.clipInfo.y > 0.5 && hasClip;
  float faceT = -1e30;
  vec3 faceN = vec3(0.0);
  if (!isCutaway) {
    if (clipLo > tNear) { faceT = clipLo; faceN = loN; }
    tNear = max(tNear, clipLo);
    tFar = min(tFar, clipHi);
  } else if (clipLo < clipHi) {
    faceT = clipHi;
    faceN = hiN;
  }

  float stepMM = P.march.x;
  float ambient = P.march.w;
  float lightI = P.ao.z;
  float shininess = P.ao.w;
  float volTerm = P.view.z;
  bool isLabelOn = P.labelInfo.x > 0.5;
  ivec3 matDims = textureSize(matTex, 0);
  mat3 gradToMM3 = mat3(P.gradToMM);
  vec3 L = P.light.xyz;
  vec3 lightDF = (P.mm2frac * vec4(L, 0.0)).xyz;
  vec3 h = normalize(L - dir);
  vec3 clipColorLin = srgbToLinear(P.clipColor.rgb);
  float stepRatio = P.lighting.y * stepMM / P.tf.w;
  float liftScale = 1.5 * P.ext.x;
  float ert = isDeferred ? 0.985 : 0.995;
  vec3 occScale = vec3(textureSize(gradTex, 0)) / (2.0 * vec3(textureSize(extTex, 0)));

  // A hidden background marches no anatomy; overlays below still draw.
  if (P.labelInfo.w < 0.5) { tFar = tNear; }
  vec4 acc = vec4(0.0);
  float prevMag = 0.0;
  vec3 prevN = vec3(0.0);

  // Mode 1 (unbiased stochastic): separate A (ambient/AO) and B (direct/shadow)
  // reservoirs so unlit samples never steal the shadow cone from lit ones.
  float pickSumA = 0.0;
  float pickLumA = 0.0;
  vec3 pickPfA = vec3(0.0);
  vec3 pickNA = vec3(0.0);
  vec3 pickA = vec3(0.0);
  float pickSumB = 0.0;
  float pickLumB = 0.0;
  vec3 pickPfB = vec3(0.0);
  vec3 pickNB = vec3(0.0);
  vec3 pickB = vec3(0.0);

  // Mode 2 (2-layer deferred lockstep): splits the front surface slab (4 voxels)
  // from deeper structures, then traces 1-2 cone pairs after the loop.
  float clusterDist = 2.0 * P.ext.x;
  float t0Start = -1e30;
  vec3 sumA0 = vec3(0.0);
  vec3 sumB0 = vec3(0.0);
  float wSum0 = 0.0;
  vec3 pfSum0 = vec3(0.0);
  vec3 nSum0 = vec3(0.0);
  vec3 sumA1 = vec3(0.0);
  vec3 sumB1 = vec3(0.0);
  float wSum1 = 0.0;
  vec3 pfSum1 = vec3(0.0);
  vec3 nSum1 = vec3(0.0);

  float rayJitter = isDeferred ? fract(bn0 + 0.37 + phi1f) : rand();
  float t = tNear + stepMM * rayJitter;
  bool inEmpty = true;
  for (int i = 0; i < 8192; i++) {
    if (isCutaway && t >= clipLo && t < clipHi) {
      t += ceil((clipHi - t) / stepMM) * stepMM;
      inEmpty = true;
    }
    if (t >= tFar) { break; }
    float tSample = t;
    vec3 pf = ro + df * t;
    float stepScale = isDeferred ? (1.0 + 1.5 * acc.a) : 1.0;
    float curStep = stepMM * stepScale;
    t += curStep;
    bool onCut = tSample >= faceT && tSample - faceT < 1.5 * P.tf.w;
    if (inEmpty && !onCut) {
      vec3 opf = pf * occScale;
      if (textureLod(extTex, opf, P.ext.y + 1.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 2.0 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      if (textureLod(extTex, opf, P.ext.y - 1.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 0.5 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      if (textureLod(extTex, opf, 0.0).g <= 0.0) {
        prevMag = 0.0;
        t = tSample + max(curStep, 0.25 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        continue;
      }
      inEmpty = false;
    }
    uint id = 0u;
    if (isLabelOn) {
      uint stepIdx = uint(max(0.0, floor((tSample - tNear) / stepMM + 0.5)));
      id = materialId(pf, matDims, matSeed, stepIdx);
      if (id == HIDDEN_LABEL || (id == 0u && P.labelInfo.y <= 0.0)) {
        prevMag = 0.0;
        if (!onCut && textureLod(extTex, pf * occScale, 0.0).g <= 0.0) {
          inEmpty = true;
          t = tSample + max(curStep, 0.25 * P.ext.z);
          if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
        }
        continue;
      }
    }
    vec4 gh = textureLod(gradTex, pf, 0.0);
    float hu = gh.w;
    vec3 g = gradToMM3 * gh.xyz;
    float mag = length(g);
    vec2 uv = tfUV(hu, onCut ? P.tf.z : mag, P.tf);
    vec4 c = textureLod(tfColor, uv, 0.0);
    c.a = classifyAlpha(id, c.a, hu, P.labelInfo);
    if (c.a < 0.001) {
      prevMag = 0.0;
      if (!onCut && textureLod(extTex, pf * occScale, 0.0).g <= 0.0) {
        inEmpty = true;
        t = tSample + max(curStep, 0.25 * P.ext.z);
        if (isCutaway && tSample < clipLo && t > clipLo) { t = clipLo; }
      }
      continue;
    }
    vec4 m = textureLod(tfMat, uv, 0.0);
    float specular = m.r;
    float surfBase = m.g;
    if (id != 0u && P.labelInfo.z > 0.0) {
      c = vec4(mix(c.rgb, material(2u * id).rgb, P.labelInfo.z), c.a);
    } else if (id != 0u) {
      c = vec4(material(2u * id).rgb, c.a);
      vec4 mat = material(2u * id + 1u);
      surfBase = max(m.g, mat.w);
      specular = mat.z * surfBase;
    }
    if (depth >= 1.0 && c.a >= 0.01 && P.lighting.y > 0.0) { depth = tSample * depthPerMM; }
    float a = 1.0 - pow(1.0 - min(c.a, 0.9999), stepRatio * stepScale);
    if (onCut && id == 0u) { a = 1.0 - (1.0 - a) * exp(-cutExtinction(c.a) * curStep); }
    if (a < 0.0005) {
      prevMag = 0.0;
      continue;
    }
    vec3 n = -g / max(mag, 1e-6);
    if (mag < prevMag) { n = prevN; }
    if (onCut) { n = faceN; }
    prevMag = mag;
    prevN = n;
    if (dot(n, dir) > 0.0) { n = -n; }

    float spec = specular * P.view.w;
    float surf = onCut ? 1.0 : surfBase;
    float weight = (1.0 - acc.a) * a;
    float tint = onCut ? P.clipColor.w : 0.0;
    vec3 albedo = mix(srgbToLinear(c.rgb), clipColorLin, tint);
    float ndl = max(dot(n, L), 0.0);
    float diffuse = mix(volTerm, ndl, surf);
    float sp = 0.0;
    if (spec > 0.0 && ndl > 0.0) {
      sp = spec * pow(max(dot(n, h), 0.0), shininess);
    }
    vec3 A = albedo * ambient;
    vec3 B = albedo * (lightI * diffuse) + vec3(lightI * sp);
    if (onCut) {
      A = albedo * 0.6;
      B = vec3(0.0);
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
      acc += vec4((A + B) * weight, weight);
      if (weight > 0.002) {
        float lumA = dot(A, LUMA) + 1e-6;
        float wA = weight * lumA;
        pickSumA += wA;
        if (rand() * pickSumA < wA) {
          pickLumA = lumA;
          pickPfA = pf;
          pickNA = n;
          pickA = A;
        }
        if (any(greaterThan(B, vec3(0.0)))) {
          float lumB = dot(B, LUMA) + 1e-6;
          float wB = weight * lumB;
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
      acc += vec4((A + B) * weight, weight);
      if (weight > 0.002) {
        vec3 lift = pf + (P.mm2frac * vec4(n * liftScale, 0.0)).xyz;
        acc = vec4(acc.rgb - weight * secondaryLoss(lift, n, A, B, lightDF, hasClip), acc.a);
      }
    }
    if (acc.a > ert) { break; }
  }

  if (isDeferred) {
    vec3 litRgb = vec3(0.0);
    float coneJitter0 = fract(bn1 + 0.53 + phi1f);
    if (wSum0 > 0.0) {
      float nLen0 = length(nSum0);
      vec3 n0 = nLen0 > 1e-4 ? nSum0 / nLen0 : -dir;
      vec3 lift0 = (pfSum0 / wSum0) + (P.mm2frac * vec4(n0 * liftScale, 0.0)).xyz;
      float shadow0 = 1.0;
      if (P.march.z > 0.0 && any(greaterThan(sumB0, vec3(0.0)))) {
        shadow0 = mix(1.0, coneTransmittance(lift0, lightDF, P.light.w, 1e5, hasClip, coneJitter0, 0.9, 5.0), P.march.z);
      }
      float occl0 = 1.0;
      if (P.ao.x > 0.0) {
        vec2 aoU0 = fract(vec2(bn0, bn1) + vec2(0.23, 0.71) + r2f);
        vec3 aoDir0 = sampleCosineHemisphere(n0, aoU0);
        vec3 aoDF0 = (P.mm2frac * vec4(aoDir0, 0.0)).xyz;
        occl0 = mix(1.0, coneTransmittance(lift0, aoDF0, P.ext.w, P.ao.y, hasClip, fract(coneJitter0 + 0.5), 0.9, 5.0), P.ao.x);
      }
      litRgb += sumA0 * occl0 + sumB0 * shadow0;
    }
    if (wSum1 > 0.002) {
      float nLen1 = length(nSum1);
      vec3 n1 = nLen1 > 1e-4 ? nSum1 / nLen1 : -dir;
      vec3 lift1 = (pfSum1 / wSum1) + (P.mm2frac * vec4(n1 * liftScale, 0.0)).xyz;
      float shadow1 = 1.0;
      if (P.march.z > 0.0 && any(greaterThan(sumB1, vec3(0.0)))) {
        shadow1 = mix(1.0, coneTransmittance(lift1, lightDF, P.light.w, 1e5, hasClip, fract(coneJitter0 + 0.37), 0.9, 5.0), P.march.z);
      }
      float occl1 = 1.0;
      if (P.ao.x > 0.0) {
        vec2 aoU1 = fract(vec2(bn1, bn0) + vec2(0.61, 0.19) + r2f);
        vec3 aoDir1 = sampleCosineHemisphere(n1, aoU1);
        vec3 aoDF1 = (P.mm2frac * vec4(aoDir1, 0.0)).xyz;
        occl1 = mix(1.0, coneTransmittance(lift1, aoDF1, P.ext.w, P.ao.y, hasClip, fract(coneJitter0 + 0.87), 0.9, 5.0), P.ao.x);
      }
      litRgb += sumA1 * occl1 + sumB1 * shadow1;
    } else {
      litRgb += sumA1 + sumB1;
    }
    acc = vec4(litRgb, acc.a);
  } else if (isStochastic) {
    vec3 loss = vec3(0.0);
    if (pickSumB > 0.0 && P.march.z > 0.0) {
      vec3 liftB = pickPfB + (P.mm2frac * vec4(pickNB * liftScale, 0.0)).xyz;
      float shadow = mix(1.0, coneTransmittance(liftB, lightDF, P.light.w, 1e5, hasClip, rand(), 0.5, 6.0), P.march.z);
      loss += (pickSumB / pickLumB) * pickB * (1.0 - shadow);
    }
    if (pickSumA > 0.0 && P.ao.x > 0.0) {
      vec3 liftA = pickPfA + (P.mm2frac * vec4(pickNA * liftScale, 0.0)).xyz;
      vec3 aoDir = sampleCosineHemisphere(pickNA, vec2(rand(), rand()));
      vec3 aoDF = (P.mm2frac * vec4(aoDir, 0.0)).xyz;
      float occl = mix(1.0, coneTransmittance(liftA, aoDF, P.ext.w, P.ao.y, hasClip, rand(), 0.5, 6.0), P.ao.x);
      loss += (pickSumA / pickLumA) * pickA * (1.0 - occl);
    }
    acc = vec4(acc.rgb - loss, acc.a);
  }

  // Standard overlay texture and depth-aware mix; mirrors cinematic.wgsl.
  if (P.overlayInfo.x > 0.5) {
    float overlayStep = max(stepMM, P.tf.w);
    float overlayVoxels = overlayStep * length(df * vec3(textureSize(overlayTex, 0)));
    float start = rayNear + overlayStep * rayJitter;
    float overlayT = start;
    float fastStep = 1.9 * overlayStep;
    for (int i = 0; i < 8192 && overlayT < rayFar; i++) {
      vec3 p = ro + df * overlayT;
      if ((P.overlayInfo.y < 0.5 || isVisible(p)) && textureLod(overlayTex, p, 0.0).a >= 0.01) { break; }
      overlayT += fastStep;
    }
    overlayT = start + max(0.0, floor((overlayT - fastStep - start) / overlayStep)) * overlayStep;
    vec4 overlay = vec4(0.0);
    float first = 1e30;
    float farthest = 0.0;
    for (int i = 0; i < 8192 && overlayT < rayFar; i++) {
      vec3 p = ro + df * overlayT;
      if (P.overlayInfo.y < 0.5 || isVisible(p)) {
        vec4 c = textureLod(overlayTex, p, 0.0);
        if (c.a >= 0.01) {
          first = min(first, overlayT);
          farthest = overlayT;
          float a = P.overlayInfo.w > 0.5 ? 1.0 - pow(1.0 - min(c.a, 0.9999), overlayVoxels) : c.a;
          vec3 rgb = srgbToLinear(pow(c.rgb, vec3(P.overlayInfo.z)));
          overlay += (1.0 - overlay.a) * vec4(rgb * a, a);
          if (overlay.a > 0.995) { break; }
        }
      }
      overlayT += overlayStep;
    }
    if (overlay.a > 0.001) {
      float amount = overlay.a;
      float behind = max(0.0, farthest - depth / depthPerMM) * length(df);
      if (acc.a <= 0.0) { amount = 1.0; }
      else { amount *= 1.0 - acc.a * pow(min(behind / 0.5, 1.0), 0.3); }
      acc = vec4(mix(acc.rgb, overlay.rgb, amount), max(acc.a, overlay.a));
      depth = min(depth, first * depthPerMM);
    }
  }
  accumOut = acc;
  depthOut = depth;
}`}Ut(0);var Wt=`${z}
layout(std140) uniform Display {
  vec2 res;
  float frames;
  float exposure;
  vec4 bg;
  vec4 origin; // xy: tile viewport origin, GL window px (bottom-left)
} D;
uniform sampler2D accum;
uniform sampler2D depthIn;
out vec4 outColor;

vec3 aces(vec3 x) {
  return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), vec3(0.0), vec3(1.0));
}

void main() {
  ivec2 res = ivec2(D.res);
  ivec2 p = min(ivec2(max(gl_FragCoord.xy - D.origin.xy, vec2(0.0))), res - 1);
  vec4 c = texelFetch(accum, p, 0) / max(D.frames, 1.0);
  vec3 bgLin = pow(D.bg.rgb, vec3(2.2)) * D.bg.a;
  vec3 rgb = aces(c.rgb * D.exposure) + bgLin * (1.0 - c.a);
  outColor = vec4(pow(rgb, vec3(1.0 / 2.2)), c.a + D.bg.a * (1.0 - c.a));
  gl_FragDepth = texelFetch(depthIn, p, 0).r;
}`,Gt=0,Kt=1,qt=2,Jt=4,Yt=class extends d{constructor(...e){super(...e),this.gl=null,this.marchShaders=[null,null,null],this.extinctionShader=null,this.downsampleShader=null,this.gradientShader=null,this.displayShader=null,this.vao=null,this.prepFbo=null,this.marchParams=null,this.extParams=null,this.displayParams=null,this.timerExt=null,this.frameQueries=[],this.pendingTimings=[]}ensure(e){return this.initTried||(this.initTried=!0,this.init(e)),this.isReady}init(e){if(!e.getExtension(`EXT_color_buffer_float`))return;this.gl=e,this.timerExt=e.getExtension(`EXT_disjoint_timer_query_webgl2`);let t=(t,n)=>{let r=new R(e,Rt,t);for(let[t,i]of n)e.uniformBlockBinding(r.program,e.getUniformBlockIndex(r.program,t),i);return r};try{this.marchShaders=[t(Ut(0),[[`Params`,Gt]]),null,null],this.extinctionShader=t(Vt,[[`ExtParams`,Kt]]),this.downsampleShader=t(Ht,[]),this.gradientShader=t(Bt,[]),this.displayShader=t(Wt,[[`Display`,qt]])}catch(e){h.warn(`cinematic shaders failed: ${e}`);return}this.vao=e.createVertexArray(),this.prepFbo=e.createFramebuffer();let n=t=>{let n=e.createBuffer();return e.bindBuffer(e.UNIFORM_BUFFER,n),e.bufferData(e.UNIFORM_BUFFER,t*4,e.DYNAMIC_DRAW),e.bindBuffer(e.UNIFORM_BUFFER,null),n};this.marchParams=n(140),this.extParams=n(24),this.displayParams=n(16),this.matIdTex=this._uploadMaterialIds(/* @__PURE__ */ new Uint8Array(1),[1,1,1]),this.matTable=this._texture2D(e.RGBA32F,512,1,e.RGBA,e.FLOAT,/* @__PURE__ */ new Float32Array(2048),e.NEAREST),this.isReady=!0}_params(e,t,n){let r=this.gl;r&&(r.bindTexture(t,e),k(r,t,n,n===r.NEAREST?r.NEAREST:r.LINEAR))}_texture2D(e,t,n,r,i,a,o){let s=this.gl;if(!s)throw Error(`cinematic: not initialized`);let c=s.createTexture();return this._params(c,s.TEXTURE_2D,o),s.texStorage2D(s.TEXTURE_2D,1,e,t,n),a&&(s.pixelStorei(s.UNPACK_ALIGNMENT,1),s.texSubImage2D(s.TEXTURE_2D,0,0,0,t,n,r,i,a),s.pixelStorei(s.UNPACK_ALIGNMENT,4)),s.bindTexture(s.TEXTURE_2D,null),c}_texture3D(e,t,n,r=1){let i=this.gl;if(!i)throw Error(`cinematic: not initialized`);let a=i.createTexture();return this._params(a,i.TEXTURE_3D,n),i.texStorage3D(i.TEXTURE_3D,r,t,e[0],e[1],e[2]),a}_upload3D(e,t,n,r,i){let a=this.gl;a&&(a.bindTexture(a.TEXTURE_3D,e),a.pixelStorei(a.UNPACK_ALIGNMENT,1),a.texSubImage3D(a.TEXTURE_3D,0,0,0,0,t[0],t[1],t[2],n,r,i),a.pixelStorei(a.UNPACK_ALIGNMENT,4),a.bindTexture(a.TEXTURE_3D,null))}_deleteTexture(e){this.gl?.deleteTexture(e)}_uploadIntensity(e,t){let n=this.gl;this.huTex=this._texture3D(t,n.R16F,n.LINEAR),this._upload3D(this.huTex,t,n.RED,n.HALF_FLOAT,e),this.gradTex=this._texture3D(t,n.RGBA16F,n.LINEAR)}_uploadMaterialIds(e,t){let n=this.gl;if(!n)throw Error(`cinematic: not initialized`);let r=this._texture3D(t,n.R8UI,n.NEAREST);return this._upload3D(r,t,n.RED_INTEGER,n.UNSIGNED_BYTE,e),r}_uploadMaterialTable(e){let t=this.gl;t.bindTexture(t.TEXTURE_2D,this.matTable),t.texSubImage2D(t.TEXTURE_2D,0,0,0,512,1,t.RGBA,t.FLOAT,e),t.bindTexture(t.TEXTURE_2D,null)}_uploadTF(e){let t=this.gl;if(!t)return;for(let e of[this.tfColor,this.tfMat,this.tfMaxA])t.deleteTexture(e);let n=(e,n,r,i=64)=>this._texture2D(n,256,i,r,t.UNSIGNED_BYTE,e,t.LINEAR);this.tfColor=n(e.color,t.RGBA8,t.RGBA),this.tfMat=n(e.material,t.RG8,t.RG),this.tfMaxA=this._texture2D(t.R16UI,256,1,t.RED_INTEGER,t.UNSIGNED_SHORT,e.maxAlphaPrefix,t.NEAREST),this.tf=e}_saveState(){return M(this.gl,!0)}_restoreState(e){P(this.gl,e,!0)}_offscreen(){N(this.gl,this.vao)}_bind(e,t){let n=this.gl;n.useProgram(e.program),t.forEach(([t,r,i],a)=>{n.activeTexture(n.TEXTURE0+a),n.bindTexture(r,i),n.bindSampler(a,null),n.uniform1i(e.uniforms[t]??null,a)})}_renderLayers(e,t,n,r=0){let i=this.gl,a=e.uniforms.layer??null;i.bindFramebuffer(i.FRAMEBUFFER,this.prepFbo),i.viewport(0,0,n[0],n[1]);for(let e=0;e<n[2];e++)i.framebufferTextureLayer(i.FRAMEBUFFER,i.COLOR_ATTACHMENT0,t,r,e),i.uniform1i(a,e),i.drawArrays(i.TRIANGLES,0,3)}prepare(e,t,n,r,i,a){let o=this.gl;if(!o)return this.preparedThisFrame=!0,!1;if(!this._prepareScene(e,t,n,r,i,a))return!1;if(this.needsGradient||this.needsExtinction){let e=this._saveState();this._offscreen(),this.needsGradient&&this._encodeGradient(),this.needsExtinction&&this._encodeExtinction(),o.bindFramebuffer(o.FRAMEBUFFER,this.prepFbo),o.framebufferTextureLayer(o.FRAMEBUFFER,o.COLOR_ATTACHMENT0,null,0,0),this._restoreState(e)}return!0}_encodeGradient(){let e=this.gl;e&&this.gradientShader&&this.huTex&&this.gradTex&&this.geometry&&(this._bind(this.gradientShader,[[`huTex`,e.TEXTURE_3D,this.huTex]]),this._renderLayers(this.gradientShader,this.gradTex,this.geometry.dims),e.deleteTexture(this.huTex),this.huTex=null,this.needsGradient=!1)}_encodeExtinction(){let e=this.gl,t=this.geometry,n=this.tf;if(!e||!t||!n||!this.extinctionShader||!this.downsampleShader||!this.extParams||!this.gradTex||!this.tfColor||!this.tfMaxA||!this.matIdTex||!this.matTable)return;let r=t.dims.map(e=>Math.ceil(e/2)),i=Math.floor(Math.log2(Math.max(...r)))+1;e.deleteTexture(this.extTex);let a=this._texture3D(r,e.RG16F,e.LINEAR_MIPMAP_NEAREST,i);this.extTex=a,e.bindBuffer(e.UNIFORM_BUFFER,this.extParams),e.bufferSubData(e.UNIFORM_BUFFER,0,g(t,n,this.labelInfo,this.options?.opacityCorrection)),e.bindBufferBase(e.UNIFORM_BUFFER,Kt,this.extParams),this._bind(this.extinctionShader,[[`tfPrefix`,e.TEXTURE_2D,this.tfMaxA],[`gradTex`,e.TEXTURE_3D,this.gradTex],[`tfColor`,e.TEXTURE_2D,this.tfColor],[`matTex`,e.TEXTURE_3D,this.matIdTex],[`matTable`,e.TEXTURE_2D,this.matTable]]),this._renderLayers(this.extinctionShader,a,r),this._bind(this.downsampleShader,[[`src`,e.TEXTURE_3D,a]]);for(let t=1;t<i;t++)e.texParameteri(e.TEXTURE_3D,e.TEXTURE_BASE_LEVEL,t-1),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAX_LEVEL,t-1),this._renderLayers(this.downsampleShader,a,r.map(e=>Math.max(1,e>>t)),t);e.texParameteri(e.TEXTURE_3D,e.TEXTURE_BASE_LEVEL,0),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAX_LEVEL,i-1),e.bindTexture(e.TEXTURE_3D,null),this.needsExtinction=!1}_createTile(e,t){let n=this.gl;if(!n)throw Error(`cinematic: not ready`);let r=this._texture2D(n.RGBA16F,e,t,n.RGBA,n.HALF_FLOAT,null,n.NEAREST),i=this._texture2D(n.R32F,e,t,n.RED,n.FLOAT,null,n.NEAREST),a=e=>{let t=n.createFramebuffer();return n.bindFramebuffer(n.FRAMEBUFFER,t),e.forEach((e,t)=>{n.framebufferTexture2D(n.FRAMEBUFFER,n.COLOR_ATTACHMENT0+t,n.TEXTURE_2D,e,0)}),n.drawBuffers(e.map((e,t)=>n.COLOR_ATTACHMENT0+t)),t},o=n.getParameter(n.FRAMEBUFFER_BINDING),s={width:e,height:t,accum:r,depth:i,firstFbo:a([r,i]),accumFbo:a([r]),frame:0,key:``,maxFrames:1,usedThisFrame:!1};return n.bindFramebuffer(n.FRAMEBUFFER,o),s}_freeTile(e){let t=this.gl;t&&(t.deleteTexture(e.accum),t.deleteTexture(e.depth),t.deleteFramebuffer(e.firstFbo),t.deleteFramebuffer(e.accumFbo))}_marchShader(e){let t=this.marchShaders[e];if(t)return t;let n=this.gl;if(!n)return null;try{let t=new R(n,Rt,Ut(e));return n.uniformBlockBinding(t.program,n.getUniformBlockIndex(t.program,`Params`),Gt),this.marchShaders[e]=t,t}catch(t){return h.warn(`cinematic mode ${e} shader failed: ${t}`),null}}draw(e){let t=this.gl,n=this.options;if(!t||!n||!this.geometry||!this.tf||!this.displayShader||!this.extTex)return;let r=n.isDeferredLighting?2:+!!n.isStochasticLighting,i=this._marchShader(r);if(!i)return;let{tile:a,width:o,height:s}=this._acquireTile(e,n),c=this._saveState();if(a.frame<a.maxFrames){let r=x(e,a.frame,this.geometry,this.tf,n,this.labelInfo,!!this.overlayTex);t.bindBuffer(t.UNIFORM_BUFFER,this.marchParams),t.bufferSubData(t.UNIFORM_BUFFER,0,r),t.bindBufferBase(t.UNIFORM_BUFFER,Gt,this.marchParams),this._offscreen(),this._bind(i,[[`gradTex`,t.TEXTURE_3D,this.gradTex],[`tfColor`,t.TEXTURE_2D,this.tfColor],[`tfMat`,t.TEXTURE_2D,this.tfMat],[`extTex`,t.TEXTURE_3D,this.extTex],[`matTex`,t.TEXTURE_3D,this.matIdTex],[`matTable`,t.TEXTURE_2D,this.matTable],[`overlayTex`,t.TEXTURE_3D,this.overlayTex??this.gradTex]]),a.frame===0?t.bindFramebuffer(t.FRAMEBUFFER,a.firstFbo):(t.bindFramebuffer(t.FRAMEBUFFER,a.accumFbo),t.enable(t.BLEND),t.blendColor(0,0,0,1/(a.frame+1)),t.blendFunc(t.CONSTANT_ALPHA,t.ONE_MINUS_CONSTANT_ALPHA)),t.viewport(0,0,o,s),a.frame===0&&this.timer.restart();let c=this.pendingTimings.length<Jt?this.timerExt:null,l=c?t.createQuery():null;c&&l&&t.beginQuery(c.TIME_ELAPSED_EXT,l),t.drawArrays(t.TRIANGLES,0,3),c&&l&&(t.endQuery(c.TIME_ELAPSED_EXT),this.frameQueries.push(l)),a.frame++}a.frame>0&&(this._restoreState(c),t.bindBuffer(t.UNIFORM_BUFFER,this.displayParams),t.bufferSubData(t.UNIFORM_BUFFER,0,p([e.rect[0],e.rect[1],o,s],1,n.exposure,e.background)),t.bindBufferBase(t.UNIFORM_BUFFER,qt,this.displayParams),t.bindVertexArray(this.vao),t.disable(t.BLEND),t.disable(t.CULL_FACE),t.enable(t.DEPTH_TEST),t.depthFunc(t.ALWAYS),t.depthMask(!0),this._bind(this.displayShader,[[`accum`,t.TEXTURE_2D,a.accum],[`depthIn`,t.TEXTURE_2D,a.depth]]),t.drawArrays(t.TRIANGLES,0,3)),this._restoreState(c)}_onBeginFrame(){this._readTimings()}_onEndFrame(){this.frameQueries.length>0&&(this.pendingTimings.push({queries:this.frameQueries,generation:this.timer.generation}),this.frameQueries=[])}_readTimings(){let e=this.gl,t=this.timerExt;if(e&&t)for(;this.pendingTimings.length>0;){let{queries:n,generation:r}=this.pendingTimings[0],i=n[n.length-1];if(!e.getQueryParameter(i,e.QUERY_RESULT_AVAILABLE))return;this.pendingTimings.shift();let a=e.getParameter(t.GPU_DISJOINT_EXT),o=0;for(let t of n)o+=e.getQueryParameter(t,e.QUERY_RESULT),e.deleteQuery(t);a||this.timer.add(o/1e6,r)}}destroy(){let e=this.gl;if(e){for(let e of this.tiles.values())this._freeTile(e);this.tiles.clear(),this._freeVolume();for(let t of[...this.frameQueries,...this.pendingTimings.flatMap(e=>e.queries)])e.deleteQuery(t);this.frameQueries=[],this.pendingTimings=[],e.deleteTexture(this.matIdTex),e.deleteTexture(this.matTable);for(let t of[this.marchParams,this.extParams,this.displayParams])e.deleteBuffer(t);for(let t of[...this.marchShaders,this.extinctionShader,this.downsampleShader,this.gradientShader,this.displayShader])t&&e.deleteProgram(t.program);e.deleteVertexArray(this.vao),e.deleteFramebuffer(this.prepFbo),this.matIdTex=this.matTable=null,this.marchParams=this.extParams=this.displayParams=null,this.marchShaders=[null,null,null],this.extinctionShader=this.downsampleShader=null,this.gradientShader=this.displayShader=null,this.vao=null,this.prepFbo=null,this.gl=null,this.isReady=!1}}},Xt=`#version 300 es
precision highp float;

uniform vec2 canvasSize;
uniform float opacity;
uniform vec4 rect;  // x, y, width, height in pixels
uniform float radiusPx;
uniform float borderPx;
uniform vec4 borderColor;

out vec2 vUv;
out vec2 vLocalPos;

void main() {
    int vIdx = gl_VertexID;
    
    // Define quad vertices: 0, 1, 2, 3 -> (0,0), (1,0), (0,1), (1,1)
    vec2 pos = vec2(0.0);
    if (vIdx == 1) { pos.x = 1.0; }
    else if (vIdx == 2) { pos.y = 1.0; }
    else if (vIdx == 3) { pos.x = 1.0; pos.y = 1.0; }
    
    // Map to pixel position using rect
    vec2 pixelPos = rect.xy + pos * rect.zw;
    
    // Convert to NDC
    vec2 ndc = (pixelPos / canvasSize) * 2.0 - 1.0;
    
    // Flip Y for NDC
    gl_Position = vec4(ndc.x, -ndc.y, 0.0, 1.0);
    
    // Sample horizontally across colormap
    vUv = vec2(pos.x, 0.5);
    vLocalPos = pos;
}
`,Zt=`#version 300 es
precision highp float;

uniform sampler2D colormapTex;
uniform float opacity;
uniform vec4 rect;  // x, y, width, height in pixels
uniform float radiusPx;
uniform float borderPx;
uniform vec4 borderColor;

in vec2 vUv;
in vec2 vLocalPos;
out vec4 fragColor;

float roundedRectDistance(vec2 localPos, vec2 size, float radius) {
    float r = max(radius, 0.0);
    vec2 halfSize = size * 0.5;
    vec2 q = abs(localPos - halfSize) - (halfSize - vec2(r));
    return length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - r;
}

void main() {
    vec2 size = rect.zw;
    vec2 local = vLocalPos * size;
    float dist = roundedRectDistance(local, size, radiusPx);
    if (dist > 0.0) {
        discard;
    }
    vec4 color = texture(colormapTex, vUv);
    if (borderPx > 0.0) {
        vec2 innerSize = size - vec2(2.0 * borderPx);
        if (innerSize.x > 0.0 && innerSize.y > 0.0) {
            vec2 innerLocal = local - vec2(borderPx);
            float innerRadius = max(radiusPx - borderPx, 0.0);
            float innerDist = roundedRectDistance(innerLocal, innerSize, innerRadius);
            if (innerDist > 0.0) {
                fragColor = vec4(borderColor.rgb, borderColor.a * opacity);
                return;
            }
        } else {
            fragColor = vec4(borderColor.rgb, borderColor.a * opacity);
            return;
        }
    }
    fragColor = vec4(color.rgb, opacity);
}
`,Qt=class extends o{constructor(...e){super(...e),this._gl=null,this._shader=null,this._colorbars=[]}init(e){this.isReady||=(this._gl=e,this._shader=new R(e,Xt,Zt),!0)}resize(e,t,n,r=0){this.setCanvasSize(t,n,r)}setContentRect(e){this.updateContentRect(e)}setOpacity(e,t){this._opacity=t}buildColorbars(e,t,n){if(this.isReady){this.applyBackColor(n);for(let t of this._colorbars)e.deleteTexture(t);this._colorbars=[],this._colorbarInfos=t;for(let n of t){let t=s(n.colormapName,n.isInverted),r=e.createTexture();r&&(e.bindTexture(e.TEXTURE_2D,r),k(e,e.TEXTURE_2D,e.LINEAR),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,256,1,0,e.RGBA,e.UNSIGNED_BYTE,t),this._colorbars.push(r))}}}configure(e,t={}){this.applyOptions(t)}draw(e,t){if(!this.isReady||this._colorbars.length===0||!this._shader)return;this._shader.use(e);let{rects:n}=Ve(this._colorbarInfos,this.getLayout()),{radiusPx:r,borderPx:i}=st(n.length>0?n[0].h:0);this._shader.uniforms.canvasSize&&e.uniform2f(this._shader.uniforms.canvasSize,this._canvasWidth,this._canvasHeight),this._shader.uniforms.opacity&&e.uniform1f(this._shader.uniforms.opacity,this._opacity),this._shader.uniforms.radiusPx&&e.uniform1f(this._shader.uniforms.radiusPx,r),this._shader.uniforms.borderPx&&e.uniform1f(this._shader.uniforms.borderPx,i),this._shader.uniforms.borderColor&&e.uniform4f(this._shader.uniforms.borderColor,this._borderColor[0],this._borderColor[1],this._borderColor[2],this._borderColor[3]),e.depthMask(!1),e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE),e.enable(e.BLEND),A(e);for(let t=0;t<this._colorbars.length;t++){let r=n[t];this._shader.uniforms.rect&&e.uniform4f(this._shader.uniforms.rect,r.x,r.y,r.w,r.h),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,this._colorbars[t]),this._shader.uniforms.colormapTex&&e.uniform1i(this._shader.uniforms.colormapTex,0),e.drawArrays(e.TRIANGLE_STRIP,0,4)}e.depthMask(!0),e.enable(e.DEPTH_TEST),e.enable(e.CULL_FACE)}hasColorbar(){return this._colorbars.length>0}destroy(){let e=this._gl;if(e){for(let t of this._colorbars)e.deleteTexture(t);this._colorbars=[],this._shader?.program&&e.deleteProgram(this._shader.program),this._shader=null,this.isReady=!1,this._gl=null}}},$t=(1<<30)-1,en=e=>{let t=e?`flat `:``;return`#version 300 es
precision highp float;
uniform mat4 mvpMtx;
uniform mat4 normMtx;
uniform float opacity;
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec4 color;
${t}out vec4 vClr;
${t}out vec3 vN;
out vec3 vPos;

void main() {
    gl_Position = mvpMtx * vec4(position, 1.0);
    vN = normalize((normMtx * vec4(normal, 0.0)).xyz);
    vClr = vec4(color.rgb, opacity);
    vPos = position;
}
`},tn=en(!1),nn=en(!0),B=(e,t=``,n=!1)=>{let r=n?`flat `:``;return`#version 300 es
precision highp float;
${r}in vec4 vClr;
${r}in vec3 vN;
${t}out vec4 fragColor;
${e}`},rn=`
void main() {
    vec3 r = vec3(0.0, 0.0, 1.0);
    vec3 n = normalize(vN);
    vec3 l = normalize(vec3(0.0, 10.0, 5.0));
    float lightNormDot = dot(n, l);
    vec3 a = vClr.rgb * ambient;
    vec3 d = max(lightNormDot, 0.0) * vClr.rgb * 0.5;
    float s = specular * pow(max(dot(reflect(-l, n), r), 0.0), shininess);
    fragColor = vec4(a + d + s, vClr.a);
}
`,an=`uniform float ambient;
uniform float specular;
uniform float shininess;
`,on=B(rn,an,!0),sn=B(rn,an,!1),cn=B(`
void main() {
    float edge0 = 0.1;
    float edge1 = 0.25;
    vec3 viewDir = vec3(0.0, 0.0, 1.0);
    vec3 n = normalize(vN);
    float cosTheta = abs(dot(n, viewDir));
    float alpha = 1.0 - smoothstep(edge0, edge1, cosTheta);
    if (alpha <= 0.0) {
        discard;
    }
    fragColor = vec4(0.0, 0.0, 0.0, vClr.a * alpha);
}
`),ln=B(`
void main() {
    float thresh = 0.4;
    vec3 viewDir = vec3(0.0, 0.0, 1.0);
    vec3 n = normalize(vN);
    float cosTheta = abs(dot(n, viewDir));
    float edgeWidth = 0.05;
    vec3 d = smoothstep(thresh - edgeWidth, thresh + edgeWidth, cosTheta) * vClr.rgb;
    fragColor = vec4(d, vClr.a);
}
`),un=B(`
void main() {
    vec3 n = normalize(vN);
    vec3 dx = dFdx(n);
    vec3 dy = dFdy(n);
    vec3 xneg = n - dx;
    vec3 xpos = n + dx;
    vec3 yneg = n - dy;
    vec3 ypos = n + dy;
    float depth = length(gl_FragCoord.xyz);
    float curv = (cross(xneg, xpos).y - cross(yneg, ypos).x) / depth;
    curv = 1.0 - (curv + 0.5);
    curv = clamp(curv, 0.0, 1.0);
    curv = pow(curv, 0.5);
    vec3 r = vec3(0.0, 0.0, 1.0);
    float ambient = 0.6;
    float diffuse = 0.6;
    float specular = 0.2;
    float shininess = 10.0;
    vec3 l = normalize(vec3(0.0, 10.0, 2.0));
    float lightNormDot = dot(n, l);
    vec3 a = vClr.rgb * ambient * curv;
    vec3 d = max(lightNormDot, 0.0) * vClr.rgb * diffuse;
    float s = specular * pow(max(dot(reflect(-l, n), r), 0.0), shininess);
    fragColor = vec4(a + d + s, vClr.a);
}
`,`in vec3 vPos;
`),dn=B(`
void main() {
    float ambient = 0.35;
    float diffuse = 0.6;
    vec3 n = normalize(vN);
    vec3 l = normalize(vec3(0.0, 7.0, 5.0));
    float lightNormDot = dot(n, l);
    vec3 a = vClr.rgb * ambient;
    vec3 d = max(lightNormDot, 0.0) * vClr.rgb * diffuse;
    fragColor = vec4(a + d, vClr.a);
}
`),fn=B(`
const float C1 = 0.429043;
const float C2 = 0.511664;
const float C3 = 0.743125;
const float C4 = 0.886227;
const float C5 = 0.247708;
const vec3 L00 = vec3(0.871297, 0.875222, 0.864470);
const vec3 L1m1 = vec3(0.175058, 0.245335, 0.312891);
const vec3 L10 = vec3(0.034675, 0.036107, 0.037362);
const vec3 L11 = vec3(-0.004629, -0.029448, -0.048028);
const vec3 L2m2 = vec3(-0.120535, -0.121160, -0.117507);
const vec3 L2m1 = vec3(0.003242, 0.003624, 0.007511);
const vec3 L20 = vec3(-0.028667, -0.024926, -0.020998);
const vec3 L21 = vec3(-0.077539, -0.086325, -0.091591);
const vec3 L22 = vec3(-0.161784, -0.191783, -0.219152);

vec3 irradiance(vec3 dir) {
    vec3 n = vec3(dir.x, dir.z, -dir.y);
    return C1 * L22 * (n.x * n.x - n.y * n.y) + C3 * L20 * n.z * n.z
        + C4 * L00 - C5 * L20
        + 2.0 * C1 * (L2m2 * n.x * n.y + L21 * n.x * n.z + L2m1 * n.y * n.z)
        + 2.0 * C2 * (L11 * n.x + L1m1 * n.y + L10 * n.z);
}

void main() {
    vec3 v = vec3(0.0, 0.0, 1.0);
    vec3 l = vec3(0.0, 0.422618, 0.906308);
    vec3 n = normalize(vN);
    vec3 d = vClr.rgb * irradiance(-reflect(n, l));
    float s = 0.25 * pow(max(dot(n, normalize(l + v)), 0.0), 400.0);
    float edge = min(1.0, 1.0 + 0.05 * (max(dot(n, v), 0.0) - 0.5));
    fragColor = vec4((d + s) * edge, vClr.a);
}
`),pn=`
vec3 studioShade(vec3 rgb, vec3 n, vec3 l) {
    float ambient = 0.6;
    float diffuse = 0.4;
    float wrapped = 0.5 + 0.5 * dot(normalize(n), l);
    return rgb * (ambient + diffuse * wrapped);
}
`,mn=B(`${pn}
void main() {
    // 25 degrees above the viewer
    vec3 l = vec3(0.0, 0.422618, 0.906308);
    fragColor = vec4(studioShade(vClr.rgb, vN, l), vClr.a);
}
`),hn=B(`
float stepmix(float a, float b, float E, float x) {
    return mix(a, b, smoothstep(a - E, a + E, x));
}

void main() {
    vec3 r = vec3(0.0, 0.0, 1.0);
    float ambient = 0.3;
    float diffuse = 0.6;
    float specular = 0.5;
    float shininess = 50.0;
    vec3 n = normalize(vN);
    vec3 l = normalize(vec3(0.0, 10.0, 5.0));
    float df = max(0.0, dot(n, l));
    float sf = pow(max(dot(reflect(-l, n), r), 0.0), shininess);
    const float A = 0.1;
    const float B = 0.3;
    const float C = 0.6;
    const float D = 1.0;
    float E_df = fwidth(df);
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
    float E_sf = fwidth(sf);
    if (sf > 0.5 - E_sf && sf < 0.5 + E_sf) {
        sf = smoothstep(0.5 - E_sf, 0.5 + E_sf, sf);
    } else {
        sf = step(0.5, sf);
    }
    vec3 a = vClr.rgb * ambient;
    vec3 d = df * vClr.rgb * diffuse;
    fragColor = vec4(a + d + (specular * sf), vClr.a);
}
`),gn=B(`
void main() {
    vec3 r = vec3(0.0, 0.0, 1.0);
    float ambient = 0.3;
    float diffuse = 0.6;
    float specular = 0.25;
    float shininess = 10.0;
    float penWidth = 0.6;
    vec3 n = normalize(vN);
    vec3 l = normalize(vec3(0.0, 10.0, 5.0));
    float lightNormDot = dot(n, l);
    float view = abs(dot(n, r));
    if (penWidth < view) {
        discard;
    }
    vec3 a = vClr.rgb * ambient;
    vec3 d = max(lightNormDot, 0.0) * vClr.rgb * diffuse;
    float s = specular * pow(max(dot(reflect(l, n), r), 0.0), shininess);
    fragColor = vec4(a + d + s, vClr.a);
}
`),_n=B(`
void main() {
    fragColor = vClr;
}
`),vn=B(`
void main() {
    float LINE_WIDTH_PX = ccPlanes[3].z;
    if (LINE_WIDTH_PX <= 0.0) discard;
    const float TILT_STRENGTH = 1.0;
    vec3 d = vPos - crosscutMM.xyz;
    vec3 ad = abs(d);
    vec3 fd = fwidth(vPos);
    float minDist = min(ad.x, min(ad.y, ad.z));
    if (minDist > crosscutMM.w) discard;
    float tiltX = length(fd.yz);
    float tiltY = length(fd.xz);
    float tiltZ = length(fd.xy);
    float tfX = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltX), 0.0, 1.0);
    float tfY = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltY), 0.0, 1.0);
    float tfZ = clamp(1.0 / (1.0 + TILT_STRENGTH * tiltZ), 0.0, 1.0);
    vec3 halfWidth;
    halfWidth.x = (LINE_WIDTH_PX * 0.5) * fd.x * tfX;
    halfWidth.y = (LINE_WIDTH_PX * 0.5) * fd.y * tfY;
    halfWidth.z = (LINE_WIDTH_PX * 0.5) * fd.z * tfZ;
    vec3 edgeA = 1.0 - smoothstep(vec3(0.0), halfWidth, ad);
    float edgeAlpha = max(edgeA.x, max(edgeA.y, edgeA.z));
    if (edgeAlpha <= 1e-4) discard;
    fragColor = vec4(vClr.rgb, vClr.a * edgeAlpha);
}
`,`uniform vec4 crosscutMM;
uniform mat4 ccPlanes;
in vec3 vPos;
`),yn=`#version 300 es
precision highp float;
precision highp int;
precision highp usampler2D;
uniform mat4 mvpMtx;
uniform float opacity;
uniform mat4 ccPlanes;
uniform usampler2D vertWords;
uniform usampler2D triWords;
// Location 0: drawing with attribute 0 disabled is emulated (slowly) on
// desktop GL. crosscut2 has its own VAO, so this does not clash with position.
layout(location = 0) in uint entry;
out vec4 vClr;
out float vEdgePx;
flat out float vHalfPx;

uint word(usampler2D tex, uint w) {
    uint texW = uint(textureSize(tex, 0).x);
    return texelFetch(tex, ivec2(int(w % texW), int(w / texW)), 0).r;
}

void vertexAt(uint idx, out vec3 p, out vec4 c) {
    uint w = idx * 7u;
    p = uintBitsToFloat(uvec3(word(vertWords, w), word(vertWords, w + 1u), word(vertWords, w + 2u)));
    // unpackUnorm4x8 is GLSL ES 3.10; WebGL2 is 3.00.
    c = vec4((uvec4(word(vertWords, w + 6u)) >> uvec4(0u, 8u, 16u, 24u)) & 0xFFu) / 255.0;
}

void main() {
    int corner = gl_VertexID;
    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
    vClr = vec4(0.0);
    vEdgePx = 0.0;
    vHalfPx = 0.0;
    // Indices are padded to whole clusters, so every tri is in range.
    uint tri = (entry & ${$t}u) * 64u + uint(gl_InstanceID % 64);
    vec4 pl = ccPlanes[int(entry >> 30u)];
    vec3 p[3];
    vec4 c[3];
    vertexAt(word(triWords, tri * 3u), p[0], c[0]);
    vertexAt(word(triWords, tri * 3u + 1u), p[1], c[1]);
    vertexAt(word(triWords, tri * 3u + 2u), p[2], c[2]);
    vec3 s = vec3(dot(pl.xyz, p[0]), dot(pl.xyz, p[1]), dot(pl.xyz, p[2])) - pl.w;
    // Half-open side test (s >= 0) yields exactly 0 or 2 crossed edges.
    vec3 hit[2];
    vec4 hitClr[2];
    int n = 0;
    for (int e = 0; e < 3; e++) {
        int f = (e + 1) % 3;
        if ((s[e] >= 0.0) != (s[f] >= 0.0)) {
            float t = s[e] / (s[e] - s[f]);
            hit[n] = mix(p[e], p[f], t);
            hitClr[n] = mix(c[e], c[f], t);
            n++;
        }
    }
    if (n < 2) return;
    vec2 halfVp = 0.5 * ccPlanes[3].xy;
    vec4 a = mvpMtx * vec4(hit[0], 1.0);
    vec4 b = mvpMtx * vec4(hit[1], 1.0);
    vec2 sa = a.xy / a.w * halfVp;
    vec2 sb = b.xy / b.w * halfVp;
    vec2 d = sb - sa;
    float len = length(d);
    vec2 dir = len > 1e-6 ? d / len : vec2(1.0, 0.0);
    vec2 nrm = vec2(-dir.y, dir.x);
    // Quad corners as two triangles: (0,1,2) (2,1,3) over A-/A+/B-/B+.
    const int QUAD[6] = int[6](0, 1, 2, 2, 1, 3);
    int q = QUAD[corner];
    bool atB = q >= 2;
    float side = (q == 0 || q == 2) ? -1.0 : 1.0;
    float halfPx = 0.5 * ccPlanes[3].z;
    float extent = halfPx + 1.0; // one pixel fringe for antialiasing
    // Square caps (extend by the half width) close the joins between segments.
    vec2 px = (atB ? sb + dir * halfPx : sa - dir * halfPx) + nrm * side * extent;
    gl_Position = vec4(px / halfVp, 0.0, 1.0);
    vClr = vec4((atB ? hitClr[1] : hitClr[0]).rgb, opacity);
    vEdgePx = side * extent;
    vHalfPx = halfPx;
}
`,bn={phong:sn,crevice:un,crosscut:vn,crosscut2:`#version 300 es
precision highp float;
in vec4 vClr;
in float vEdgePx;
flat in float vHalfPx;
out vec4 fragColor;

void main() {
    float alpha = clamp(vHalfPx + 0.5 - abs(vEdgePx), 0.0, 1.0);
    if (alpha <= 0.0) discard;
    fragColor = vec4(vClr.rgb, vClr.a * alpha);
}
`,flat:on,harmonics:fn,matte:dn,outline:gn,rim:ln,silhouette:cn,studio:mn,toon:hn,vertexColor:_n},xn=`#version 300 es
precision highp float;
uniform mat4 mvp;
uniform vec4 slice;
uniform int stage;
layout(location = 0) in vec3 position;
layout(location = 1) in vec3 normal;
layout(location = 2) in vec4 color;
out vec3 vColor;
out vec3 vNormal;
out float vHeight;

void main() {
  vColor = color.rgb;
  vNormal = normal;
  vHeight = dot(slice.xyz, position);
  gl_Position = mvp * vec4(position, 1.0);
  // Reset: clear the scene's depth behind the compass
  if (stage == 0) gl_Position.z = 1.0;
}
`,Sn=`#version 300 es
precision highp float;
uniform highp vec4 slice;
// The studio light in model space
uniform highp vec4 light;
uniform highp int stage;
in vec3 vColor;
in vec3 vNormal;
in float vHeight;
out vec4 fragColor;
${pn}
void main() {
  if (stage == 1 && vHeight < 0.0) discard;
  if (stage == 2 && vHeight >= 0.0) discard;
  fragColor = vec4(studioShade(vColor, vNormal, light.xyz), stage == 2 ? slice.w : 1.0);
}
`,Cn=`
// PAQD easing: piecewise-linear alpha from the primary label's probability,
// with volumePaqdUniforms as [t0, t1, y1, y2]. Shared across render, depth
// pick, and 2D slice shaders. Mirrors paqdEaseAlpha in wgpu/volumeShaderLib.ts.
float paqdEaseAlpha(float alpha, vec4 u) {
    float t0 = u[0];
    float t1 = 0.5 * (u[0] + u[1]);
    float t2 = u[1];
    float y0 = 0.0;
    float y1 = abs(u[2]);
    float y2 = abs(u[3]);
    if (alpha <= t0) { return y0; }
    if (alpha <= t1) { return mix(y0, y1, (alpha - t0) / (t1 - t0)); }
    if (alpha <= t2) { return mix(y1, y2, (alpha - t1) / (t2 - t1)); }
    return y2;
}
`,wn=`
// Display gamma on a classified colour. Alpha is untouched so occlusion and
// thresholding stay invariant; e = 1 is an exact no-op.
vec3 applyGamma(vec3 rgb, float e) {
  if (e == 1.0) { return rgb; }
  return pow(max(rgb, vec3(0.0)), vec3(e));
}
`,Tn=`#version 300 es
precision highp float;

layout(location = 0) in vec3 aPos;

uniform mat4 mvpMtx;
uniform mat4 matRAS;
// Tiled-volume fields. Pass-through values for non-chunked volumes:
//   volumeTexDimsFull = full RAS volume dims
//   chunkSubOrigin    = (0,0,0)
//   chunkSubSize      = (1,1,1)
//   dataOriginTexFrac = (0,0,0)
//   dataSizeTexFrac   = (1,1,1)
uniform vec3 volumeTexDimsFull;
uniform vec3 chunkSubOrigin;
uniform vec3 chunkSubSize;
uniform vec3 dataOriginTexFrac;
uniform vec3 dataSizeTexFrac;
out vec3 vColor;

void main() {
  // Place this draw's cube into the chunk texture footprint in the full
  // volume's [0,1] cube. For non-chunked draws, drawOrigin=0 and drawSize=1.
  vec3 safeDataSize = max(dataSizeTexFrac, vec3(1e-8));
  vec3 drawOrigin = chunkSubOrigin - chunkSubSize * (dataOriginTexFrac / safeDataSize);
  vec3 drawSize = chunkSubSize / safeDataSize;
  vec3 subPos = drawOrigin + aPos * drawSize;
  vec3 texVox = volumeTexDimsFull;
  vec3 voxelSpacePos = (subPos * texVox) - 0.5;
  vec3 vPos = (vec4(voxelSpacePos, 1.0) * matRAS).xyz;
  gl_Position = mvpMtx * vec4(vPos, 1.0);
  vColor = subPos;
}
`,En=`#version 300 es
precision highp float;
precision highp int;
precision highp sampler3D;
precision highp sampler2D;

const int MAX_CLIP_PLANES = ${D.MAX_CLIP_PLANES};

uniform mat4 mvpMtx;
uniform mat4 matRAS;
uniform vec3 volScale;
uniform vec3 rayDir;
uniform float isClipCutaway;
uniform float clipPlaneOverlay;
uniform vec4 clipPlanes[MAX_CLIP_PLANES];
uniform sampler3D volume;

// Tiled-volume fields. Pass-through values for non-chunked volumes:
//   volumeTexDimsFull = full RAS volume dims
//   chunkSubOrigin    = (0,0,0)
//   chunkSubSize      = (1,1,1)
//   dataOriginTexFrac = (0,0,0)
//   dataSizeTexFrac   = (1,1,1)
// The vertex shader scales the unit cube into the chunk texture footprint
// (data plus halo) so separately-rasterized chunk cubes overlap by their
// halo. The fragment shader clips ray marching back to the chunk's owned
// data sub-cube, and chunkTexCoord remaps samples into
// [dataOrigin, dataOrigin+dataSize], letting trilinear sampling pull from
// halo voxels without double-counting them.
uniform vec3 volumeTexDimsFull;
uniform vec3 chunkSubOrigin;
uniform vec3 chunkSubSize;
uniform vec3 dataOriginTexFrac;
uniform vec3 dataSizeTexFrac;

in vec3 vColor;
out vec4 FragColor;

// Volume render mode, mirroring VOLUME_RENDER_MODE in NVConstants.ts. It is a
// float, so always compare by proximity: a \`> 0.5\` test reads SLICES as MAXIMUM.
uniform float renderMode;
const float RENDER_MODE_MAXIMUM = ${D.RENDER_MODE_MAXIMUM}.0;
const float RENDER_MODE_SLICES = ${D.RENDER_MODE_SLICES}.0;
// The three crosshair planes in full-volume texture fraction, for
// RENDER_MODE_SLICES. 1.0 when unused, which is off-cube and hits nothing.
uniform vec3 sliceFrac;
// volumeIsAlphaClipDark. A voxel the colormap made fully transparent is dropped
// rather than painted, which is what lets the planes behind a SLICES plane show
// through. The 2D tiles take the same flag; the ray-march never needed it,
// because it samples that alpha directly.
uniform float isAlphaClipDark;

bool isRenderMode(float mode) {
  return abs(renderMode - mode) < 0.5;
}
${Cn}${wn}
vec3 chunkTexCoord(vec3 samplePos) {
  vec3 chunkLocal = (samplePos - chunkSubOrigin) / chunkSubSize;
  return dataOriginTexFrac + chunkLocal * dataSizeTexFrac;
}

vec2 rayAxisRange(float start, float dir, float boxMin, float boxMax) {
  if (abs(dir) < 1e-8) {
    if (start < boxMin || start > boxMax) {
      return vec2(1e20, -1e20);
    }
    return vec2(-1e20, 1e20);
  }
  float t0 = (boxMin - start) / dir;
  float t1 = (boxMax - start) / dir;
  return vec2(min(t0, t1), max(t0, t1));
}

vec2 rayBoxRange(vec3 startObj, vec3 dir, vec3 boxMin, vec3 boxMax) {
  vec2 rx = rayAxisRange(startObj.x, dir.x, boxMin.x, boxMax.x);
  vec2 ry = rayAxisRange(startObj.y, dir.y, boxMin.y, boxMax.y);
  vec2 rz = rayAxisRange(startObj.z, dir.z, boxMin.z, boxMax.z);
  return vec2(max(rx.x, max(ry.x, rz.x)), min(rx.y, min(ry.y, rz.y)));
}

float frac2ndc(vec3 frac) {
  vec4 pos = vec4(frac.xyz, 1.0);
  vec4 dim = vec4(volumeTexDimsFull, 1.0);
  pos = pos * dim;
  vec4 shim = vec4(-0.5, -0.5, -0.5, 0.0);
  pos += shim;
  vec4 mm = transpose(matRAS) * pos;
  vec4 clipPos = mvpMtx * vec4(mm.xyz, 1.0);
  float z_ndc = clipPos.z / clipPos.w;
  return (z_ndc + 1.0) / 2.0;
}

vec3 GetBackPosition(vec3 startTex) {
  // Clip ray to the chunk's sub-cube in object space, not the full cube.
  // For non-chunked: subMin=0, subMax=volScale (identical to original).
  vec3 subMin = chunkSubOrigin * volScale;
  vec3 subMax = (chunkSubOrigin + chunkSubSize) * volScale;
  vec3 startObj = startTex * volScale;
  vec2 range = rayBoxRange(startObj, rayDir, subMin, subMax);
  float t = max(range.y, max(range.x, 0.0));
  return (startObj + (rayDir * t)) / volScale;
}

vec3 GetFrontPosition(vec3 startTex) {
  vec3 subMin = chunkSubOrigin * volScale;
  vec3 subMax = (chunkSubOrigin + chunkSubSize) * volScale;
  vec3 startObj = startTex * volScale;
  float t = max(rayBoxRange(startObj, rayDir, subMin, subMax).x, 0.0);
  return (startObj + (rayDir * t)) / volScale;
}

vec3 GetFullFrontPosition(vec3 startTex) {
  vec3 startObj = startTex * volScale;
  float t = rayBoxRange(startObj, -rayDir, vec3(0.0), volScale).y;
  return (startObj - (rayDir * t)) / volScale;
}

// Phase of this ray's sample lattice, in steps, on (0,1]. It is anchored to the
// full volume's front face, not to the chunk being drawn, so every chunk along
// one ray shares a single lattice and seams do not reset the ray phase.
float raySamplePhase(vec3 startTex, float stepSize) {
  vec3 fullFront = GetFullFrontPosition(startTex);
  float traveled = length(startTex - fullFront);
  float grid = traveled / max(stepSize, 1e-8);
  // Continue the full-volume centered sample lattice through each chunk.
  // If a global sample lands exactly on a chunk boundary, use the next
  // sample in the nearer chunk so the boundary is not double-counted.
  float phase = floor(grid + 0.5) + 0.5 - grid;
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
float snapToSampleLattice(float dist, float phase, float stepSize) {
  float n = floor(dist / max(stepSize, 1e-8) - phase);
  return (phase + max(n, 0.0)) * stepSize;
}

// see if clip plane trims ray sampling range sampleStartEnd.x..y
void clipSampleRange(vec3 dir, vec4 rayStart, vec4 clipPlane, inout vec2 sampleStartEnd, inout bool hasClip) {
  const float CSR_EPS = 1e-6;
  // quick exit: no clip plane
  if (clipPlane.a > 1.0 || clipPlane.a < -1.0) {
    return;
  }
  float depth = - clipPlane.a;
  hasClip = true;
  // quick exit: empty range
  if ((sampleStartEnd.y - sampleStartEnd.x) <= CSR_EPS) {
    return;
  }
  // Which side does the ray start on? (plane eqn: dot(n, p-0.5) + a = 0)
  float sampleSide = dot(clipPlane.xyz, rayStart.xyz - 0.5) + depth;
  bool startsFront = (sampleSide < 0.0);
  float dis = -1.0;
  // plane normal dot ray direction
  float cdot = dot(dir, clipPlane.xyz);
  // avoid division by 0 for near-parallel plane
  if (abs(cdot) >= CSR_EPS) {
    dis = (-depth - dot(clipPlane.xyz, rayStart.xyz - 0.5)) / cdot;
  }
  if (dis < 0.0 || dis > sampleStartEnd.y + CSR_EPS) {
    if (startsFront) {
      sampleStartEnd = vec2(0.0, 0.0);
    }
    return;
  }
  bool frontface = (cdot > 0.0);
  if (frontface) {
    sampleStartEnd.x = max(sampleStartEnd.x, dis);
  } else {
    sampleStartEnd.y = min(sampleStartEnd.y, dis);
  }
  // if nothing remains, mark empty
  if (sampleStartEnd.y - sampleStartEnd.x <= CSR_EPS) {
    sampleStartEnd = vec2(0.0, 0.0);
  }
}
`,Dn=Tn,On=`
vec4 packDepth(float d) {
  d = clamp(d, 0.0, 1.0);
  vec3 enc = fract(vec3(1.0, 255.0, 65025.0) * d);
  enc -= enc.yzz * vec3(1.0 / 255.0, 1.0 / 255.0, 0.0);
  return vec4(enc, 1.0);
}
`,kn=`${En}
uniform float numVolumes;
uniform float backOpacity;
uniform sampler3D overlay;
uniform vec4 paqdUniforms;
uniform sampler3D paqd;
uniform sampler3D drawing;

// The layers sampleSlice (gl/renderShader.ts) composites on a plane over the
// base and the overlay: a PAQD label with a non-zero eased alpha, or a painted
// drawing voxel, is drawn even where both of those are transparent, so it has
// to be pickable there too. Same nearest texel, same thresholds as the render.
// A missing layer is the 2-voxel placeholder, which the size guard skips.
// Mirrored in wgpu/depthPick.ts and, for chunked volumes the GPU pick cannot
// sample, in view/planeVisibility.ts.
bool planeLayerVisible(vec3 volCoord) {
  if (textureSize(paqd, 0).x > 2) {
    ivec3 pDims = textureSize(paqd, 0);
    vec4 raw = texelFetch(paqd, clamp(ivec3(volCoord * vec3(pDims)), ivec3(0), pDims - 1), 0);
    if (raw.b + raw.a > 0.004 && paqdEaseAlpha(raw.b, paqdUniforms) > 0.0) { return true; }
  }
  if (textureSize(drawing, 0).x > 2) {
    ivec3 dDims = textureSize(drawing, 0);
    vec4 dc = texelFetch(drawing, clamp(ivec3(volCoord * vec3(dDims)), ivec3(0), dDims - 1), 0);
    if (dc.a > 0.0) { return true; }
  }
  return false;
}

${On}
void main() {
  vec3 rayStart = vColor;
  vec3 start = GetFrontPosition(rayStart);
  vec3 backPosition = GetBackPosition(rayStart);
  vec3 dirVec = backPosition - start;
  float len = length(dirVec);
  if (!(len > 0.0) || len > 3.0) {
    discard;
  }
  vec3 dir = dirVec / len;
  vec3 texVox = volumeTexDimsFull;
  float lenVox = length(dirVec * texVox);
  if (lenVox < 0.5) {
    discard;
  }
  // SLICES mode draws three planes, not a marched surface, so the pick lands on
  // the nearest VISIBLE plane hit. Visibility must be the same rule the render
  // uses (background baked alpha, the overlay, a PAQD label or the drawing), or
  // a double-click lands somewhere the user cannot see. Mirrored in
  // wgpu/depthPick.ts.
  if (isRenderMode(RENDER_MODE_SLICES)) {
    float best = -1.0;
    for (int k = 0; k < 3; k++) {
      if (abs(dir[k]) < 1e-8) { continue; }
      float tk = (sliceFrac[k] - start[k]) / dir[k];
      if (tk < 0.0 || tk >= len) { continue; }
      if (best >= 0.0 && tk >= best) { continue; }
      vec3 pos = start + dir * tk;
      // The same visibility rule sampleSlice draws with: without alpha clipping
      // the whole plane is a solid slab, so every in-cube hit is pickable.
      bool visible = isAlphaClipDark <= 0.5;
      // backOpacity 0: a channel stack, whose drawn channels are all in the overlay.
      if (!visible && backOpacity > 0.0) visible = texture(volume, chunkTexCoord(pos)).a > 0.0;
      if (!visible && numVolumes > 1.0) {
        visible = texture(overlay, chunkTexCoord(pos)).a > 0.0;
      }
      if (!visible) { visible = planeLayerVisible(chunkTexCoord(pos)); }
      if (visible) { best = tk; }
    }
    if (best < 0.0) {
      discard;
    }
    float sliceDepth = frac2ndc(start + dir * best);
    FragColor = packDepth(sliceDepth);
    gl_FragDepth = sliceDepth;
    return;
  }
  // Save original ray for overlay passes (overlay ignores clip planes)
  vec3 origStart = start;
  float origLen = len;
  float stepSize = len / lenVox;
  vec4 deltaDir = vec4(dir * stepSize, stepSize);
  vec2 sampleRange = vec2(0.0, len);
  bool cutaway = isClipCutaway > 0.5;
  bool hasClip = false;
  for (int i = 0; i < MAX_CLIP_PLANES; i++) {
    clipSampleRange(dir, vec4(start, 0.0), clipPlanes[i], sampleRange, hasClip);
  }
  bool isClip = (sampleRange.x > 0.0) || ((sampleRange.y < len) && (sampleRange.y > 0.0));
  // Check if clip plane configuration eliminates background entirely; a
  // channel stack (backOpacity 0) picks from the overlay, which holds every
  // drawn channel, so a hidden volumes[0] cannot answer.
  bool skipBackground = backOpacity <= 0.0;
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
  float origRan = raySamplePhase(origStart, stepSize);
  float ran = origRan;
  float stepSizeFast = stepSize * 1.9;
  vec4 deltaDirFast = vec4(dir * stepSizeFast, stepSizeFast);
  // --- Background depth pick ---
  float bgDepth = 1.0;
  bool bgHit = false;
  if (!skipBackground) {
    if (!cutaway && isClip) {
      start += dir * sampleRange.x;
      len = sampleRange.y - sampleRange.x;
    }
    ran = raySamplePhase(start, stepSize);
    vec4 samplePos = vec4(start + dir * (stepSize * ran), stepSize * ran);
    vec4 samplePosStart = samplePos;
    // Fast pass
    for (int j = 0; j < 1024; j++) {
      if (samplePos.a > len) { break; }
      if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
        samplePos += deltaDirFast;
        continue;
      }
      float alpha = texture(volume, chunkTexCoord(samplePos.xyz)).a;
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
      for (int fi = 0; fi < 2048; fi++) {
        if (samplePos.a > len) { break; }
        if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
          samplePos += deltaDir;
          continue;
        }
        float alpha = texture(volume, chunkTexCoord(samplePos.xyz)).a;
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
  // keeps [sampleRange.x, sampleRange.y], cutaway skips it; see
  // renderShader.ts clipPassSkip). The pick must march the same clipped ray,
  // or a double-click lands on invisible cut-away voxels in front of the
  // plane. Gate on hasClip, matching the render. ---
  float overDepth = 1.0;
  bool overHit = false;
  bool clipOverlay = (clipPlaneOverlay > 0.5) && hasClip;
  if (numVolumes > 1.0) {
    vec4 overSamplePos = vec4(origStart + dir * (stepSize * origRan), stepSize * origRan);
    vec4 overSamplePosStart = overSamplePos;
    // Overlay fast pass
    for (int oj = 0; oj < 1024; oj++) {
      if (overSamplePos.a > origLen) { break; }
      if (clipOverlay && !cutaway && overSamplePos.a > sampleRange.y) { break; }
      bool ovInRange = overSamplePos.a >= sampleRange.x && overSamplePos.a <= sampleRange.y;
      if (clipOverlay && (cutaway ? ovInRange : !ovInRange)) {
        overSamplePos += deltaDirFast;
        continue;
      }
      float alpha = texture(overlay, overSamplePos.xyz).a;
      if (alpha >= 0.01) { break; }
      overSamplePos += deltaDirFast;
    }
    if (overSamplePos.a < origLen) {
      overSamplePos -= deltaDirFast;
      if (overSamplePos.a < 0.0) { overSamplePos = overSamplePosStart; }
      // Overlay fine pass
      for (int oi = 0; oi < 2048; oi++) {
        if (overSamplePos.a > origLen) { break; }
        if (clipOverlay && !cutaway && overSamplePos.a > sampleRange.y) { break; }
        bool ovInRange = overSamplePos.a >= sampleRange.x && overSamplePos.a <= sampleRange.y;
        if (clipOverlay && (cutaway ? ovInRange : !ovInRange)) {
          overSamplePos += deltaDir;
          continue;
        }
        float alpha = texture(overlay, overSamplePos.xyz).a;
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
  }
  float finalDepth;
  if (bgHit && overHit) {
    finalDepth = min(bgDepth, overDepth);
  } else if (bgHit) {
    finalDepth = bgDepth;
  } else {
    finalDepth = overDepth;
  }
  FragColor = packDepth(finalDepth);
  gl_FragDepth = finalDepth;
}
`,An=`#version 300 es
precision highp float;
uniform mat4 mvpMtx;
in vec3 position;
in vec3 normal;
in vec4 color;

void main() {
  gl_Position = mvpMtx * vec4(position, 1.0);
}
`,jn=`#version 300 es
precision highp float;
out vec4 fragColor;
${On}
void main() {
  vec4 packed = packDepth(gl_FragCoord.z);
  // alpha=0.5 signals "mesh" hit (volume uses alpha=1.0)
  fragColor = vec4(packed.xyz, 0.5);
}
`,V=/* @__PURE__ */ new WeakMap;function Mn(e){if(V.has(e))return;let t={};for(let[n,r]of Object.entries(bn))t[n]=new R(e,n===`flat`?nn:n===`crosscut2`?yn:tn,r);let n=new R(e,An,jn);V.set(e,{shaders:t,depthPickShader:n})}function Nn(e,t=`phong`){let n=V.get(e);if(!n)throw Error(`mesh.init() not called for this context`);let r=n.shaders[t]||n.shaders.phong;if(!r)throw Error(`Shader ${t} not initialized`);return{aPosition:e.getAttribLocation(r.program,`position`),aNormal:e.getAttribLocation(r.program,`normal`),aColor:e.getAttribLocation(r.program,`color`)}}function H(e,t,n,r){e.enableVertexAttribArray(t),e.vertexAttribPointer(t,3,e.FLOAT,!1,28,ke.position),e.enableVertexAttribArray(n),e.vertexAttribPointer(n,3,e.FLOAT,!1,28,ke.normal),e.enableVertexAttribArray(r),e.vertexAttribPointer(r,4,e.UNSIGNED_BYTE,!0,28,ke.color)}function Pn(e,t,n){let r=lt(t),i=e.createVertexArray();if(!i)throw Error(`Failed to create mesh VAO`);e.bindVertexArray(i);let a=e.createBuffer();if(!a)throw e.bindVertexArray(null),Error(`Failed to create mesh vertex buffer`);e.bindBuffer(e.ARRAY_BUFFER,a),e.bufferData(e.ARRAY_BUFFER,r,e.STATIC_DRAW);let o=V.get(e);if(!o)throw Error(`mesh.init() not called for this context`);let s=n!==`crosscut2`&&o.shaders[n]||o.shaders.phong;if(!s)throw Error(`Missing shader for type ${n}`);H(e,e.getAttribLocation(s.program,`position`),e.getAttribLocation(s.program,`normal`),e.getAttribLocation(s.program,`color`));let c=e.createBuffer();if(!c)throw e.bindVertexArray(null),Error(`Failed to create mesh index buffer`);e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,c);let l=fe(t);return e.bufferData(e.ELEMENT_ARRAY_BUFFER,l,e.STATIC_DRAW),e.bindVertexArray(null),{vao:i,vertexBuffer:a,indexBuffer:c,indexCount:l.length,vertexBytes:r.byteLength}}function Fn(e,t,n={}){let{shaderType:r=`phong`,sliceShaderType:i=``}=n;return{...Pn(e,t,r),shaderType:r,sliceShaderType:i}}function In(e,t,n){if(!n.vertexBuffer)return!1;let r=t.positions.length/3*28;if(n.vertexBytes!==r)return!1;e.bindBuffer(e.ARRAY_BUFFER,n.vertexBuffer),e.bufferSubData(e.ARRAY_BUFFER,0,pe(n,t)),e.bindBuffer(e.ARRAY_BUFFER,null);let i=U.get(n);return i&&(i.isStale=!0),!0}var U=/* @__PURE__ */ new WeakMap,Ln=/* @__PURE__ */ new WeakSet,Rn=/* @__PURE__ */ new WeakMap;function zn(e,t,n,r){let i=e.getParameter(e.MAX_TEXTURE_SIZE),a=Math.max(1,Math.min(n,i)),o=Math.ceil(n/a);if(o>i)return!1;let s=Math.floor(n/a),c=n-s*a;e.bindTexture(e.TEXTURE_2D,t);let l=Rn.get(t);l&&l[0]===a&&l[1]===o||(e.texImage2D(e.TEXTURE_2D,0,e.R32UI,a,o,0,e.RED_INTEGER,e.UNSIGNED_INT,null),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.NEAREST),Rn.set(t,[a,o])),e.pixelStorei(e.UNPACK_ALIGNMENT,4);let u=r instanceof Uint32Array;u||e.bindBuffer(e.PIXEL_UNPACK_BUFFER,r);let d=(t,n,i,a)=>{u?e.texSubImage2D(e.TEXTURE_2D,0,0,t,n,i,e.RED_INTEGER,e.UNSIGNED_INT,r,a):e.texSubImage2D(e.TEXTURE_2D,0,0,t,n,i,e.RED_INTEGER,e.UNSIGNED_INT,a*4)};return s>0&&d(0,a,s,0),c>0&&d(s,c,1,s*a),u||e.bindBuffer(e.PIXEL_UNPACK_BUFFER,null),!0}function Bn(e,t,n){if(Ln.has(n))return null;let r=U.get(n);if(!r){let t=e.createTexture(),i=e.createTexture(),a=e.createBuffer(),o=e.createVertexArray();if(!t||!i||!a||!o)return null;e.bindVertexArray(o),e.bindBuffer(e.ARRAY_BUFFER,a),e.enableVertexAttribArray(0),e.vertexAttribIPointer(0,1,e.UNSIGNED_INT,4,0),e.vertexAttribDivisor(0,64),e.bindVertexArray(null),e.bindBuffer(e.ARRAY_BUFFER,null),r={vertWords:t,triWords:i,listBuffer:a,vao:o,isStale:!0,clusters:null},U.set(n,r)}if(r.isStale){let t=(n.vertexBytes??0)/4;if(!n.vertexBuffer||!zn(e,r.vertWords,t,n.vertexBuffer))return h.warn(`crosscut2: mesh too large for a vertex texture`),Ln.add(n),null;r.isStale=!1}let i=De(t);if(r.clusters!==i){let a=ct(fe(t),i.order);if(!zn(e,r.triWords,a.length,a))return h.warn(`crosscut2: mesh too large for an index texture`),Ln.add(n),null;r.clusters=i}return r}function Vn(e,t){let n=U.get(t);n&&(e.deleteTexture(n.vertWords),e.deleteTexture(n.triWords),e.deleteBuffer(n.listBuffer),e.deleteVertexArray(n.vao),U.delete(t))}function Hn(e,t,n,r,i){if(i[14]<=0)return;let a=Bn(e,t,n);if(!a?.clusters)return;let o=ut(a.clusters,i);o.length!==0&&(e.bindBuffer(e.ARRAY_BUFFER,a.listBuffer),e.bufferData(e.ARRAY_BUFFER,o,e.STREAM_DRAW),e.bindBuffer(e.ARRAY_BUFFER,null),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,a.vertWords),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,a.triWords),e.activeTexture(e.TEXTURE0),r.uniforms.vertWords&&e.uniform1i(r.uniforms.vertWords,0),r.uniforms.triWords&&e.uniform1i(r.uniforms.triWords,1),e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE),e.enable(e.BLEND),A(e),e.bindVertexArray(a.vao),e.drawArraysInstanced(e.TRIANGLES,0,6,o.length*64),e.bindVertexArray(null),e.enable(e.DEPTH_TEST),e.enable(e.CULL_FACE))}function Un(e,t,[n,r,i]){t.uniforms.ambient&&e.uniform1f(t.uniforms.ambient,n),t.uniforms.specular&&e.uniform1f(t.uniforms.specular,r),t.uniforms.shininess&&e.uniform1f(t.uniforms.shininess,i)}function Wn(e,t,n,r,i,a,o){let s=V.get(e)?.shaders[t];return s?(s.use(e),s.uniforms.mvpMtx&&e.uniformMatrix4fv(s.uniforms.mvpMtx,!1,n),s.uniforms.normMtx&&e.uniformMatrix4fv(s.uniforms.normMtx,!1,r),s.uniforms.opacity&&e.uniform1f(s.uniforms.opacity,i),s.uniforms.crosscutMM&&a&&e.uniform4fv(s.uniforms.crosscutMM,a),s.uniforms.ccPlanes&&o&&e.uniformMatrix4fv(s.uniforms.ccPlanes,!1,o),s):null}function Gn(e,t,n,r,i=1){Wn(e,t,n,r,i)}function Kn(e,t,n,r,i,a=1,o,s,c,l=!1){let u=o||t.shaderType||`phong`;if(l&&u===`crosscut2`)return;let d=Wn(e,u,r,i,a,s,c);if(!d){!l&&V.has(e)&&h.warn(`Unknown mesh shader type: ${u}`);return}if(Un(e,d,at(t)),u===`crosscut2`){c&&Hn(e,t,n,d,c);return}let f=u===`crosscut`;f?(e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE)):(e.enable(e.DEPTH_TEST),e.depthFunc(l?e.GREATER:e.LESS),e.enable(e.CULL_FACE),e.cullFace(e.BACK)),l&&e.depthMask(!1),e.enable(e.BLEND),A(e),e.bindVertexArray(n.vao),e.drawElements(e.TRIANGLES,n.indexCount,e.UNSIGNED_INT,0),e.bindVertexArray(null),l&&(e.depthFunc(e.LESS),e.depthMask(!0)),f&&(e.enable(e.DEPTH_TEST),e.enable(e.CULL_FACE))}function qn(e,t,n){let r=V.get(e);r&&(r.depthPickShader.use(e),r.depthPickShader.uniforms.mvpMtx&&e.uniformMatrix4fv(r.depthPickShader.uniforms.mvpMtx,!1,n),e.disable(e.BLEND),e.enable(e.DEPTH_TEST),e.depthFunc(e.LESS),e.enable(e.CULL_FACE),e.cullFace(e.BACK),e.bindVertexArray(t.vao),e.drawElements(e.TRIANGLES,t.indexCount,e.UNSIGNED_INT,0),e.bindVertexArray(null))}function Jn(e,t){Vn(e,t),t.vao&&e.deleteVertexArray(t.vao),t.vertexBuffer&&e.deleteBuffer(t.vertexBuffer),t.indexBuffer&&e.deleteBuffer(t.indexBuffer)}function Yn(e){let t=V.get(e);if(t){for(let n of Object.values(t.shaders))n?.program&&e.deleteProgram(n.program);t.depthPickShader?.program&&e.deleteProgram(t.depthPickShader.program),V.delete(e)}}var Xn=0,Zn=1,Qn=2,$n=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._vao=null,this._buffer=null,this._count=0}init(e){if(this.isReady)return;this._gl=e,this._shader=new R(e,xn,Sn),this._vao=e.createVertexArray(),this._buffer=e.createBuffer();let t=n();this._count=t.byteLength/28,e.bindVertexArray(this._vao),e.bindBuffer(e.ARRAY_BUFFER,this._buffer),e.bufferData(e.ARRAY_BUFFER,t,e.STATIC_DRAW),H(e,0,1,2),e.bindVertexArray(null),this.isReady=!0}draw(e,t,n){if(!this.isReady||!this._shader||t.length===0)return;this._shader.use(e);let{mvp:r,slice:i,light:a,stage:o}=this._shader.uniforms,s=(t,n,r)=>{e.uniform1i(o,t),e.depthFunc(n),e.colorMask(r,r,r,r),e.drawArrays(e.TRIANGLES,0,this._count)};e.enable(e.DEPTH_TEST),e.depthMask(!0),e.disable(e.CULL_FACE),e.enable(e.BLEND),A(e),e.bindVertexArray(this._vao);for(let{rect:o,uniforms:c}of t){let[t,l,u,d]=o;e.viewport(n[0]+t,n[1]-l-d,u,d),e.uniformMatrix4fv(r,!1,c,0,16),e.uniform4fv(i,c,16,4),e.uniform4fv(a,c,20,4),s(Xn,e.ALWAYS,!1),s(Zn,e.LESS,!0),s(Qn,e.LESS,!1),s(Qn,e.EQUAL,!0)}e.bindVertexArray(null),e.depthFunc(e.LESS),e.enable(e.CULL_FACE)}destroy(){this._gl&&=(j(this._gl,this._shader,this._vao,this._buffer),this.isReady=!1,this._shader=null,this._vao=null,this._buffer=null,null)}},er={opacity:1,shaderType:`phong`},tr=class extends E{constructor(...e){super(...e),this.gl=null,this.cylinders=[],this._cache=new C(1)}init(e,t,n,r){this.gl=e,this.destroy();let i=ee();for(let a=0;a<6;a++){let a=e.createVertexArray();if(!a)throw Error(`Failed to create crosshair VAO`);e.bindVertexArray(a);let o=e.createBuffer();if(!o)throw e.bindVertexArray(null),Error(`Failed to create crosshair vertex buffer`);e.bindBuffer(e.ARRAY_BUFFER,o),e.bufferData(e.ARRAY_BUFFER,2408,e.DYNAMIC_DRAW),H(e,t,n,r);let s=e.createBuffer();if(!s)throw e.bindVertexArray(null),Error(`Failed to create crosshair index buffer`);e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,s),e.bufferData(e.ELEMENT_ARRAY_BUFFER,i,e.STATIC_DRAW),e.bindVertexArray(null),this.cylinders.push({vao:a,vertexBuffer:o,indexBuffer:s,indexCount:i.length,shaderType:`phong`})}this.isReady=!0}update(e,t){if(!this.gl||!this.isReady)return;let n=this.gl;this._cache.update(e,t,0,(e,t)=>{n.bindBuffer(n.ARRAY_BUFFER,this.cylinders[e].vertexBuffer),n.bufferSubData(n.ARRAY_BUFFER,0,t)})&&n.bindBuffer(n.ARRAY_BUFFER,null)}getCylinders(){return this.cylinders}draw(e,t,n,r){this._drawCylinders(e,t,n,r,1,!1)}drawXRay(e,t,n,r,i){this._drawCylinders(e,t,n,r,i,!0)}_drawCylinders(e,t,n,r,i,a){if(this.isReady)for(let o=0;o<this.cylinders.length;o++){if(ae(o,r))continue;let s=this.cylinders[o];s.vao&&Kn(e,er,s,t,n,i,`phong`,void 0,void 0,a)}}destroy(){if(!this.gl)return;let e=this.gl;for(let t of this.cylinders)t.vao&&e.deleteVertexArray(t.vao),t.vertexBuffer&&e.deleteBuffer(t.vertexBuffer),t.indexBuffer&&e.deleteBuffer(t.indexBuffer);this.cylinders=[],this._cache.reset(),this.isReady=!1}},nr=`#version 300 es
precision highp float;

uniform vec2 canvasSize;

layout(location = 0) in vec2 position;
layout(location = 1) in vec4 color;

out vec4 vColor;

void main() {
  vec2 ndc = (position / canvasSize) * 2.0 - 1.0;
  gl_Position = vec4(ndc.x, -ndc.y, 0.0, 1.0);
  vColor = color;
}
`,rr=`#version 300 es
precision highp float;

in vec4 vColor;
out vec4 fragColor;

void main() {
  fragColor = vColor;
}
`,ir=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._geom=null,this._canvasWidth=1,this._canvasHeight=1}init(e){this.isReady||=(this._gl=e,this._geom=bt(e,[2,4]),this._shader=new R(e,nr,rr),!0)}resize(e,t,n){this._canvasWidth=t,this._canvasHeight=n}draw(e,t){if(!this.isReady||!this._shader||!this._geom||t.fillVertices.length===0||t.fillIndices.length===0)return;xt(e,this._geom,t.fillVertices,t.fillIndices),this._shader.use(e);let n=this._shader.uniforms.canvasSize;n&&e.uniform2f(n,this._canvasWidth,this._canvasHeight),e.depthMask(!1),e.disable(e.DEPTH_TEST),e.enable(e.BLEND),A(e),e.disable(e.CULL_FACE),e.bindVertexArray(this._geom.vao),e.drawElements(e.TRIANGLES,t.fillIndices.length,e.UNSIGNED_INT,0),e.bindVertexArray(null),e.enable(e.CULL_FACE),e.depthMask(!0),e.enable(e.DEPTH_TEST)}destroy(){let e=this._gl,t=this._geom;e&&t&&(j(e,this._shader,t.vao,t.vbo,t.ibo),this._geom=null,this._shader=null,this._gl=null,this.isReady=!1)}},ar=`#version 300 es
precision highp float;

uniform mat4 mvpMatrix;
uniform float opacityMultiplier;

layout(location = 0) in vec3 position;
layout(location = 1) in vec4 color;

out vec4 vColor;

void main() {
  gl_Position = mvpMatrix * vec4(position, 1.0);
  vColor = vec4(color.rgb, color.a * opacityMultiplier);
}
`,or=`#version 300 es
precision highp float;

in vec4 vColor;
out vec4 fragColor;

void main() {
  fragColor = vColor;
}
`,sr=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._geom=null}init(e){this.isReady||=(this._gl=e,this._geom=bt(e,[3,4]),this._shader=new R(e,ar,or),!0)}_drawPass(e,t,n,r,i,a){this._shader?.use(e);let o=this._shader?.uniforms.mvpMatrix;o&&e.uniformMatrix4fv(o,!1,r);let s=this._shader?.uniforms.opacityMultiplier;s&&e.uniform1f(s,a),e.enable(e.DEPTH_TEST),e.depthFunc(i),e.depthMask(!1),e.disable(e.CULL_FACE),e.enable(e.BLEND),e.blendFuncSeparate(e.SRC_ALPHA,e.ONE_MINUS_SRC_ALPHA,e.ONE,e.ONE_MINUS_SRC_ALPHA),e.bindVertexArray(t.vao),e.drawElements(e.TRIANGLES,n.indices.length,e.UNSIGNED_INT,0),e.bindVertexArray(null)}draw(e,t,n){this.isReady&&this._shader&&this._geom&&t.vertices.length!==0&&t.indices.length!==0&&(xt(e,this._geom,t.vertices,t.indices),this._drawPass(e,this._geom,t,n,e.LESS,1))}drawXRay(e,t,n,r){this.isReady&&this._shader&&this._geom&&this._drawPass(e,this._geom,t,n,e.GREATER,r)}endPasses(e){e.enable(e.CULL_FACE),e.depthFunc(e.LESS),e.depthMask(!0)}destroy(){let e=this._gl,t=this._geom;e&&t&&(j(e,this._shader,t.vao,t.vbo,t.ibo),this._geom=null,this._shader=null,this._gl=null,this.isReady=!1)}};function cr(e,t,n=He.MAX,r=w.ADDITIVE){let i=t[0]*t[1]*t[2],a=r===w.OVER,o=r===w.MAX,s=new Uint8Array(i*4);for(let t=0;t<i*4;t+=4){let i=0,c=0,l=0,u=0,d=0,f=0;for(let n of e){let e=n[t+3]/255;if(!(e<=0)){if(o)i=Math.max(i,n[t]/255*e),c=Math.max(c,n[t+1]/255*e),l=Math.max(l,n[t+2]/255*e);else{let r=a?1-e:1;i=i*r+n[t]/255*e,c=c*r+n[t+1]/255*e,l=l*r+n[t+2]/255*e}u+=e,d=Math.max(d,e),f+=e-f*e}}if(u<=0)continue;let p=n===He.ADDITIVE?Math.min(u,1):n===He.UNION?f:d,m=r===w.MEAN?u:a?f:p;s[t]=Math.min(Math.round(i/m*255),255),s[t+1]=Math.min(Math.round(c/m*255),255),s[t+2]=Math.min(Math.round(l/m*255),255),s[t+3]=Math.round(p*255)}return s}function lr(e,t){if(t===1)return e;for(let n=3;n<e.length;n+=4)e[n]=Math.round(e[n]*t);return e}var ur=vt,W=8,dr=`${Array.from({length:W},(e,t)=>`uniform sampler3D o${t};`).join(`
`)}
uniform float weight[${W}];
uniform int count;
uniform int z;
uniform int colorBlend;`,fr=Array.from({length:W},(e,t)=>`  if (count > ${t}) add(texelFetch(o${t}, v, 0) * vec4(1.0, 1.0, 1.0, weight[${t}]), A, B);`).join(`
`),pr=`void add(vec4 c, inout vec4 A, inout vec4 B) {
  float a = c.a;
  if (a <= 0.0) return;
  if (colorBlend == ${D.OVERLAY_COLOR_MAX}) {
    A.rgb = max(A.rgb, c.rgb * a);
  } else {
    float keep = colorBlend == ${D.OVERLAY_COLOR_OVER} ? 1.0 - a : 1.0;
    A.rgb = A.rgb * keep + c.rgb * a;
  }
  A.a += a;
  B.x = max(B.x, a);
  B.y = B.y + a - B.y * a;
}`,mr=`  float sum = A.a;
  if (sum <= 0.0) {
    color = vec4(0.0);
    return;
  }
  float a = alphaBlend == ${D.OVERLAY_ALPHA_ADDITIVE} ? min(sum, 1.0) : alphaBlend == ${D.OVERLAY_ALPHA_UNION} ? B.y : B.x;
  float norm = colorBlend == ${D.OVERLAY_COLOR_MEAN} ? sum : colorBlend == ${D.OVERLAY_COLOR_OVER} ? B.y : a;
  color = vec4(clamp(A.rgb / norm, 0.0, 1.0), a);`,hr=`#version 300 es
precision highp float;
precision highp sampler3D;
uniform sampler2D accA;
uniform sampler2D accB;
${dr}
layout(location = 0) out vec4 outA;
layout(location = 1) out vec4 outB;
${pr}
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 A = texelFetch(accA, p, 0);
  vec4 B = texelFetch(accB, p, 0);
  ivec3 v = ivec3(p, z);
${fr}
  outA = A;
  outB = B;
}`,gr=`#version 300 es
precision highp float;
precision highp sampler3D;
${dr}
uniform int alphaBlend;
out vec4 color;
${pr}
void main() {
  ivec3 v = ivec3(ivec2(gl_FragCoord.xy), z);
  vec4 A = vec4(0.0);
  vec4 B = vec4(0.0);
${fr}
${mr}
}`,_r=`#version 300 es
precision highp float;
uniform sampler2D accA;
uniform sampler2D accB;
uniform int alphaBlend;
uniform int colorBlend;
out vec4 color;
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 A = texelFetch(accA, p, 0);
  vec4 B = texelFetch(accB, p, 0);
${mr}
}`,G=/* @__PURE__ */ new WeakMap;function vr(e,t,n){let r=L(e,ur,t);return{program:r,u:Object.fromEntries(n.map(t=>[t,e.getUniformLocation(r,t)]))}}function yr(e){let t=G.get(e);if(t===void 0){try{t=br(e)}catch(e){h.warn(`blendOverlaysGL unavailable, blending on the CPU`,e),t=null}G.set(e,t)}return t}function br(e){return{fused:vr(e,gr,[`weight`,`count`,`z`,`alphaBlend`,`colorBlend`,...Array.from({length:W},(e,t)=>`o${t}`)]),vao:e.createVertexArray(),fbo:e.createFramebuffer()}}function xr(e,t){if(t.passes!==void 0)return t.passes;if(t.passes=null,!e.getExtension(`EXT_color_buffer_float`))return null;try{t.passes={accum:vr(e,hr,[`accA`,`accB`,`weight`,`count`,`z`,`colorBlend`,...Array.from({length:W},(e,t)=>`o${t}`)]),norm:vr(e,_r,[`accA`,`accB`,`alphaBlend`,`colorBlend`])}}catch(e){h.warn(`blendOverlaysGL: no multipass blend, blending on the CPU`,e)}return t.passes}function Sr(e,t){t.passes&&(e.deleteProgram(t.passes.accum.program),e.deleteProgram(t.passes.norm.program)),t.passes=null}function Cr(e){let t=G.get(e);G.delete(e),t&&(Sr(e,t),e.deleteProgram(t.fused.program),e.deleteVertexArray(t.vao),e.deleteFramebuffer(t.fbo))}function K(e,t,n){let r=e.createTexture();return e.bindTexture(e.TEXTURE_2D,r),e.texStorage2D(e.TEXTURE_2D,1,e.RGBA32F,t,n),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.NEAREST),r}function wr(e,t,n,r,i,a=[]){let o=yr(e);if(!o)return null;let s=t.length<=W,c=s?null:xr(e,o);if(!s&&!c)return null;let[l,u,d]=n,f=M(e),p=e.createTexture();e.bindTexture(e.TEXTURE_3D,p),k(e,e.TEXTURE_3D,e.LINEAR),e.texStorage3D(e.TEXTURE_3D,1,e.RGBA8,l,u,d),e.bindFramebuffer(e.FRAMEBUFFER,o.fbo),e.viewport(0,0,l,u),N(e,o.vao);let m=!0;c?m=Dr(e,c,p,t,n,r,i,a):Er(e,o.fused,p,t,d,r,i,a),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.TEXTURE_2D,null,0),m||(h.warn(`blendOverlaysGL: framebuffer incomplete, blending on the CPU`),e.deleteTexture(p),Sr(e,o));for(let t=0;t<W;t++)e.activeTexture(e.TEXTURE2+t),e.bindTexture(e.TEXTURE_3D,null);return e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,null),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,null),e.bindTexture(e.TEXTURE_3D,null),P(e,f),m?p:null}function Tr(e,t,n,r){for(let t=0;t<W;t++)e.activeTexture(e.TEXTURE2+t),e.bindTexture(e.TEXTURE_3D,n[t]??n[0]);let i=new Float32Array(W).fill(1);i.set(r.slice(0,W)),e.uniform1fv(t.u.weight,i),e.uniform1i(t.u.count,n.length)}function Er(e,t,n,r,i,a,o,s){e.useProgram(t.program);for(let n=0;n<W;n++)e.uniform1i(t.u[`o${n}`],2+n);e.uniform1i(t.u.alphaBlend,a),e.uniform1i(t.u.colorBlend,o),Tr(e,t,r,s),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT1,e.TEXTURE_2D,null,0),e.drawBuffers([e.COLOR_ATTACHMENT0]);for(let r=0;r<i;r++)e.framebufferTextureLayer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,n,0,r),e.uniform1i(t.u.z,r),e.drawArrays(e.TRIANGLES,0,3)}function Dr(e,t,n,r,i,a,o,s){let[c,l,u]=i,d=[[K(e,c,l),K(e,c,l)],[K(e,c,l),K(e,c,l)]],f=(t,n)=>{e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,e.TEXTURE_2D,t,0),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT1,e.TEXTURE_2D,n,0),e.drawBuffers(n?[e.COLOR_ATTACHMENT0,e.COLOR_ATTACHMENT1]:[e.COLOR_ATTACHMENT0])},p=t=>{e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,t[0]),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,t[1])};e.useProgram(t.accum.program),e.uniform1i(t.accum.u.accA,0),e.uniform1i(t.accum.u.accB,1);for(let n=0;n<W;n++)e.uniform1i(t.accum.u[`o${n}`],2+n);e.uniform1i(t.accum.u.colorBlend,o),e.useProgram(t.norm.program),e.uniform1i(t.norm.u.accA,0),e.uniform1i(t.norm.u.accB,1),e.uniform1i(t.norm.u.alphaBlend,a),e.uniform1i(t.norm.u.colorBlend,o);let m=/* @__PURE__ */ new Float32Array(4);f(d[0][0],d[0][1]);let h=e.checkFramebufferStatus(e.FRAMEBUFFER)===e.FRAMEBUFFER_COMPLETE;for(let i=0;h&&i<u;i++){let a=0;f(d[a][0],d[a][1]),e.clearBufferfv(e.COLOR,0,m),e.clearBufferfv(e.COLOR,1,m),e.useProgram(t.accum.program),e.uniform1i(t.accum.u.z,i);for(let n=0;n<r.length;n+=W){let i=r.slice(n,n+W);p(d[a]),Tr(e,t.accum,i,s.slice(n)),f(d[1-a][0],d[1-a][1]),e.drawArrays(e.TRIANGLES,0,3),a=1-a}e.useProgram(t.norm.program),p(d[a]),e.framebufferTextureLayer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,n,0,i),e.framebufferTexture2D(e.FRAMEBUFFER,e.COLOR_ATTACHMENT1,e.TEXTURE_2D,null,0),e.drawBuffers([e.COLOR_ATTACHMENT0]),e.drawArrays(e.TRIANGLES,0,3)}for(let t of d)for(let n of t)e.deleteTexture(n);return h}var q=/* @__PURE__ */ new WeakMap;function Or(e){let t=q.get(e);return t||(t={blur:L(e,kr,jr),sobel:L(e,kr,Mr)},q.set(e,t),t)}var kr=`#version 300 es
precision highp float;
layout(location = 0) in vec3 vPos;
out vec2 TexCoord;
void main() {
    TexCoord = vPos.xy;
    gl_Position = vec4((vPos.xy - vec2(0.5, 0.5)) * 2.0, 0.0, 1.0);
}`,Ar=`#version 300 es
precision highp float;
precision highp sampler3D;
in vec2 TexCoord;
out vec4 FragColor;
uniform sampler3D intensityVol;
uniform float coordZ;
uniform vec3 d;
vec3 corner(int i) {
    return vec3(float(i & 1), float((i >> 1) & 1), float(i >> 2)) * 2.0 - 1.0;
}`,jr=`${Ar}
void main() {
    vec3 vPos = vec3(TexCoord.xy, coordZ);
    float sum = 0.0;
    for (int i = 0; i < 8; i++) {
        sum += texture(intensityVol, vPos + d * corner(i)).a;
    }
    FragColor = vec4(sum * 0.125, 0.0, 0.0, 1.0);
}`,Mr=`${Ar}
void main() {
    vec3 vPos = vec3(TexCoord.xy, coordZ);
    vec3 grad = vec3(0.0);
    for (int i = 0; i < 8; i++) {
        vec3 s = corner(i);
        grad += s * texture(intensityVol, vPos + d * s).r;
    }
    // Four taps per side: 0.25 gives the gain of one central difference at
    // this radius, which is what the magnitude encoding was tuned against.
    grad *= 0.25;

    // Guarded normalize; a flat voxel stores vec3(0.0) (encoded 0.5), which
    // the render shaders' own guarded normalize turns back into "no normal".
    float len = length(grad);
    vec3 dir = len > ${D.GRADIENT_NORMAL_EPS} ? grad / len : vec3(0.0);

    // Alpha carries the gradient MAGNITUDE, LOGARITHMIC in the squared
    // gradient; see view/NVGradient.ts for why a linear one is useless.
    float g2 = dot(grad, grad);
    float magnitude = (log2(g2 + float(${Ke})) + float(${je})) * float(${it});

    FragColor = vec4(dir * 0.5 + 0.5, magnitude);
}`;function Nr(e,t,n){let r=e.createTexture();if(!r)throw Error(`Gradient texture creation failed`);return e.bindTexture(e.TEXTURE_3D,r),k(e,e.TEXTURE_3D,e.LINEAR),e.texStorage3D(e.TEXTURE_3D,1,t,...n),r}function Pr(e,t,n,r,[i,a,o]){e.useProgram(t),e.uniform1i(e.getUniformLocation(t,`intensityVol`),0),e.uniform3f(e.getUniformLocation(t,`d`),O/i,O/a,O/o);let s=e.getUniformLocation(t,`coordZ`);e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,n);for(let t=0;t<o;t++)e.uniform1f(s,(t+.5)/o),e.framebufferTextureLayer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,r,0,t),e.drawArrays(e.TRIANGLE_STRIP,0,4)}function Fr(e,t,n){let[r,i]=n,a=Or(e),{vao:o,vbo:s}=yt(e);e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,t),k(e,e.TEXTURE_3D,e.LINEAR);let c=Nr(e,e.R8,n),l=Nr(e,e.RGBA8,n),u=e.createFramebuffer();if(!u)throw Error(`Gradient framebuffer creation failed`);let d=M(e);return e.bindFramebuffer(e.FRAMEBUFFER,u),e.viewport(0,0,r,i),N(e,o),Pr(e,a.blur,t,c,n),Pr(e,a.sobel,c,l,n),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,null),P(e,d),e.deleteTexture(c),e.deleteBuffer(s),e.deleteVertexArray(o),e.deleteFramebuffer(u),l}function Ir(e){let t=q.get(e);if(t){try{e.deleteProgram(t.blur),e.deleteProgram(t.sobel)}catch(e){h.warn(`gradient.destroy: failed to delete program`,e)}q.delete(e)}}var J=/* @__PURE__ */ new WeakMap;function Lr(e){let t=J.get(e);return t||(t=qr(e),J.set(e,t),t)}function Y(e,t){let n=e.createTexture();if(!n)throw Error(`createRGBATexture: failed to create texture`);return e.bindTexture(e.TEXTURE_3D,n),k(e,e.TEXTURE_3D,e.LINEAR),e.texStorage3D(e.TEXTURE_3D,1,e.RGBA8,t[0],t[1],t[2]),e.bindTexture(e.TEXTURE_3D,null),n}function X(e,t,n,r){e.bindTexture(e.TEXTURE_3D,t),e.pixelStorei(e.UNPACK_ALIGNMENT,1),e.texSubImage3D(e.TEXTURE_3D,0,0,0,0,r[0],r[1],r[2],e.RGBA,e.UNSIGNED_BYTE,n),e.bindTexture(e.TEXTURE_3D,null)}function Rr(e,t){let{rgbaData:n,texDims:r}=$e(t),i=Y(e,r);return X(e,i,n,r),i}function zr(e,t,n){return Be(t,n,t=>Y(e,t),(t,n,r)=>X(e,t,n,r),t=>e.deleteTexture(t))}function Br(e,t){t&&e.deleteTexture(t.texture)}function Vr(e,t,n){let r=Y(e,n);return X(e,r,t,n),r}var Hr=`#version 300 es
precision highp float;
layout(location = 0) in vec3 vPos;
out vec2 TexCoord;
void main() {
    TexCoord = vPos.xy;
    gl_Position = vec4((vPos.xy - vec2(0.5, 0.5)) * 2.0, 0.0, 1.0);
}`,Ur=`#version 300 es
uniform highp usampler3D intensityVol;
`,Wr=`#version 300 es
uniform highp isampler3D intensityVol;
`,Gr=`#version 300 es
uniform highp sampler3D intensityVol;
`,Kr=`
precision highp int;
precision highp float;
in vec2 TexCoord;
out vec4 FragColor;
uniform float coordZ;
uniform float scl_slope;
uniform float scl_inter;
uniform float cal_max;
uniform float cal_min;
uniform float cal_minNeg;
uniform float cal_maxNeg;
uniform int isAlphaThreshold;
uniform int isColorbarFromZero;
uniform float overlayOpacity;
uniform int keepColormapAlpha;
uniform highp sampler2D colormap;
uniform highp sampler2D colormapNeg;
uniform mat4 mtx;
uniform int isLabel;
uniform float labelMin;
uniform float labelWidth;
// Label-boundary probe distance in input voxels; 0 = filled regions.
uniform float atlasOutline;
// Modulation: scale RGB (mode 1) or alpha (mode 2) by a second volume's
// windowed intensity. modVol holds [0,1] weights in the modulator's native
// voxel order; modMtx maps output coords -> modulator native texture coords.
uniform highp sampler3D modVol;
uniform mat4 modMtx;
uniform int modulation;

void main(void) {
    // Transform output coordinates to input coordinates using the matrix
    vec4 vx = vec4(TexCoord.xy, coordZ, 1.0) * mtx;
    // Check bounds - set transparent if outside input volume
    if ((vx.x < 0.0) || (vx.x > 1.0) ||
        (vx.y < 0.0) || (vx.y > 1.0) ||
        (vx.z < 0.0) || (vx.z > 1.0)) {
        FragColor = vec4(0.0, 0.0, 0.0, 0.0);
        return;
    }
    // Sample input volume and apply calibration: calibrated = raw * slope + intercept
    float raw = float(texture(intensityVol, vx.xyz).r);
    float f = (scl_slope * raw) + scl_inter;
    // Label colormap: discrete integer index -> LUT color
    if (isLabel != 0) {
        int rawLabel = int(round(f));
        // Index 0 is always unlabeled (air/background) -> transparent
        if (rawLabel == 0) {
            FragColor = vec4(0.0);
            return;
        }
        // Outline mode: keep only voxels on a region boundary. Probe the six
        // neighbours atlasOutline input voxels away; if every one carries the
        // same label this voxel is interior, so drop it and let the anatomy
        // show through. Neighbours are clamped to the volume, so a region
        // touching the volume edge has no border there. Mirrors orient.wgsl.
        if (atlasOutline > 0.0) {
            ivec3 dimsIn = textureSize(intensityVol, 0);
            ivec3 hi = dimsIn - ivec3(1);
            ivec3 tc = ivec3(clamp(vx.xyz * vec3(dimsIn), vec3(0.0), vec3(hi)));
            int d = int(max(1.0, floor(atlasOutline + 0.5)));
            bool isBoundary = false;
            for (int axis = 0; axis < 3; ++axis) {
                for (int s = -1; s <= 1; s += 2) {
                    ivec3 probe = tc;
                    probe[axis] = clamp(probe[axis] + s * d, 0, hi[axis]);
                    float nRaw = float(texelFetch(intensityVol, probe, 0).r);
                    if (int(round((scl_slope * nRaw) + scl_inter)) != rawLabel)
                        isBoundary = true;
                }
            }
            if (!isBoundary) {
                FragColor = vec4(0.0);
                return;
            }
        }
        int labelIdx = rawLabel - int(labelMin);
        int clampedIdx = clamp(labelIdx, 0, int(labelWidth) - 1);
        // The LUT wraps into rows of 256 (LABEL_LUT_WIDTH in NVOrient.ts).
        FragColor = texelFetch(colormap, ivec2(clampedIdx % 256, clampedIdx / 256), 0);
        if (overlayOpacity > 0.0)
            FragColor.a *= overlayOpacity;
        return;
    }
    // Positive colormap
    float mn = cal_min;
    float mx = cal_max;
    if ((isAlphaThreshold != 0) || (isColorbarFromZero != 0))
        mn = 0.0;
    float r = max(0.00001, abs(mx - mn));
    mn = min(mn, mx);
    float txl = (f - mn) / r;
    if (f > mn) {
        txl = max(txl, 2.0/256.0);
    }
    FragColor = texture(colormap, vec2(clamp(txl, 0.0, 1.0), 0.5)).rgba;
    // Negative colormap
    mn = cal_minNeg;
    mx = cal_maxNeg;
    if ((isAlphaThreshold != 0) || (isColorbarFromZero != 0))
        mx = 0.0;
    if ((cal_minNeg < cal_maxNeg) && (f < mx)) {
        r = max(0.00001, abs(mx - mn));
        mn = min(mn, mx);
        txl = 1.0 - (f - mn) / r;
        txl = max(txl, 2.0/256.0);
        FragColor = texture(colormapNeg, vec2(clamp(txl, 0.0, 1.0), 0.5));
    }
    // Overlay: make alpha binary (fully opaque or fully transparent), unless the
    // overlay is a stacked channel, which keeps its colormap's alpha ramp
    if (overlayOpacity > 0.0 && keepColormapAlpha == 0)
        FragColor.a = step(0.00001, FragColor.a);
    // Alpha threshold effects
    if (isAlphaThreshold != 0) {
        if ((cal_minNeg != cal_maxNeg) && (f < 0.0) && (f > cal_maxNeg))
            FragColor.a = pow(-f / -cal_maxNeg, 2.0);
        else if ((f > 0.0) && (cal_min > 0.0))
            FragColor.a *= pow(f / cal_min, 2.0);
    } else if (isColorbarFromZero != 0) {
        if ((cal_minNeg != cal_maxNeg) && (f < 0.0) && (f > cal_maxNeg))
            FragColor.a = 0.0;
        else if ((f > 0.0) && (cal_min > 0.0) && (f < cal_min))
            FragColor.a = 0.0;
    }
    // Modulation: scale RGB (mode 1) or alpha (mode 2) by another volume.
    if (modulation > 0) {
        vec4 mvx = vec4(TexCoord.xy, coordZ, 1.0) * modMtx;
        float w = 0.0;
        if ((mvx.x >= 0.0) && (mvx.x <= 1.0) &&
            (mvx.y >= 0.0) && (mvx.y <= 1.0) &&
            (mvx.z >= 0.0) && (mvx.z <= 1.0))
            w = texture(modVol, mvx.xyz).r;
        if (modulation == 1) FragColor.rgb *= w;
        else FragColor.a *= w;
    }
    // Bake overlay opacity into alpha for pre-integration
    if (overlayOpacity > 0.0)
        FragColor.a *= overlayOpacity;
}`;function qr(e){return{uint:L(e,Hr,Ur+Kr),sint:L(e,Hr,Wr+Kr),float:L(e,Hr,Gr+Kr)}}function Jr(e,t){return{coordZ:e.getUniformLocation(t,`coordZ`),scl_slope:e.getUniformLocation(t,`scl_slope`),scl_inter:e.getUniformLocation(t,`scl_inter`),cal_max:e.getUniformLocation(t,`cal_max`),cal_min:e.getUniformLocation(t,`cal_min`),cal_minNeg:e.getUniformLocation(t,`cal_minNeg`),cal_maxNeg:e.getUniformLocation(t,`cal_maxNeg`),isAlphaThreshold:e.getUniformLocation(t,`isAlphaThreshold`),isColorbarFromZero:e.getUniformLocation(t,`isColorbarFromZero`),overlayOpacity:e.getUniformLocation(t,`overlayOpacity`),keepColormapAlpha:e.getUniformLocation(t,`keepColormapAlpha`),colormap:e.getUniformLocation(t,`colormap`),colormapNeg:e.getUniformLocation(t,`colormapNeg`),intensityVol:e.getUniformLocation(t,`intensityVol`),mtx:e.getUniformLocation(t,`mtx`),isLabel:e.getUniformLocation(t,`isLabel`),labelMin:e.getUniformLocation(t,`labelMin`),labelWidth:e.getUniformLocation(t,`labelWidth`),atlasOutline:e.getUniformLocation(t,`atlasOutline`),modVol:e.getUniformLocation(t,`modVol`),modMtx:e.getUniformLocation(t,`modMtx`),modulation:e.getUniformLocation(t,`modulation`)}}var Yr=4;function Xr(e,t){return Pe(t,e.getParameter(e.MAX_3D_TEXTURE_SIZE),`WebGL`)}var Z=/* @__PURE__ */ new WeakMap;function Zr(e,t,n){let r=e.createTexture();if(!r)throw Error(`orientOverlay: failed to create mod texture`);return e.bindTexture(e.TEXTURE_3D,r),k(e,e.TEXTURE_3D,e.NEAREST),e.pixelStorei(e.UNPACK_ALIGNMENT,1),e.texStorage3D(e.TEXTURE_3D,1,e.R32F,t[0],t[1],t[2]),e.texSubImage3D(e.TEXTURE_3D,0,0,0,0,t[0],t[1],t[2],e.RED,e.FLOAT,n),e.bindTexture(e.TEXTURE_3D,null),r}function Qr(e){let t=Z.get(e);return t||(t=Zr(e,[1,1,1],new Float32Array([1])),Z.set(e,t),t)}function Q(e,t){return Zr(e,t.dims,t.weight)}function $r(e,t,n){e.bindTexture(e.TEXTURE_3D,t),e.pixelStorei(e.UNPACK_ALIGNMENT,1),e.texSubImage3D(e.TEXTURE_3D,0,0,0,0,n.dims[0],n.dims[1],n.dims[2],e.RED,e.FLOAT,n.weight),e.bindTexture(e.TEXTURE_3D,null)}function ei(t,n,r){let i=r?r.key:``;n.modKey!==i&&(r&&n.modTexture&&n.modDims&&e(n.modDims,r.dims)?$r(t,n.modTexture,r):(n.modTexture&&t.deleteTexture(n.modTexture),n.modTexture=r?Q(t,r):null,n.modDims=r?[...r.dims]:null),n.modKey=i)}function ti(e,t,n,r){e.activeTexture(e.TEXTURE0+Yr),e.bindTexture(e.TEXTURE_3D,n??Qr(e)),t.modVol&&e.uniform1i(t.modVol,Yr),t.modulation&&e.uniform1i(t.modulation,r?r.mode:0),t.modMtx&&e.uniformMatrix4fv(t.modMtx,!1,r?r.mtx:Ee)}function ni(e){switch(e){case 2:return{internalFormat:`R8UI`,format:`RED_INTEGER`,type:`UNSIGNED_BYTE`,shaderType:`uint`,TypedArray:Uint8Array};case 256:return{internalFormat:`R8I`,format:`RED_INTEGER`,type:`BYTE`,shaderType:`sint`,TypedArray:Int8Array};case 512:return{internalFormat:`R16UI`,format:`RED_INTEGER`,type:`UNSIGNED_SHORT`,shaderType:`uint`,TypedArray:Uint16Array};case 4:return{internalFormat:`R16I`,format:`RED_INTEGER`,type:`SHORT`,shaderType:`sint`,TypedArray:Int16Array};case 768:return{internalFormat:`R32UI`,format:`RED_INTEGER`,type:`UNSIGNED_INT`,shaderType:`uint`,TypedArray:Uint32Array};case 8:return{internalFormat:`R32I`,format:`RED_INTEGER`,type:`INT`,shaderType:`sint`,TypedArray:Int32Array};case 16:return{internalFormat:`R32F`,format:`RED`,type:`FLOAT`,shaderType:`float`,TypedArray:Float32Array};case 64:return{internalFormat:`R32F`,format:`RED`,type:`FLOAT`,shaderType:`float`,TypedArray:Float64Array,convertTo:Float32Array};default:throw Error(`Unsupported NIfTI datatype code: ${e}`)}}function ri(e,t){t&&(e.deleteTexture(t.inputTexture),e.deleteTexture(t.colormapTexture),e.deleteTexture(t.negColormapTexture),e.deleteTexture(t.outputTexture),t.modTexture&&e.deleteTexture(t.modTexture),e.deleteFramebuffer(t.framebuffer),e.deleteBuffer(t.vbo),e.deleteVertexArray(t.vao))}function ii(e,t){let n=e.img;if(!n)throw Error(`overlay2Texture: image data missing`);let r=(e.frame4D??0)*e.nVox3D,i=e.nVox3D;if(t.convertTo){let e=n instanceof ArrayBuffer?new t.TypedArray(n):n;return t.convertTo.from(e).subarray(r,r+i)}return(n instanceof ArrayBuffer?new t.TypedArray(n):n instanceof t.TypedArray?n:new t.TypedArray(n.buffer)).subarray(r,r+i)}function ai(e,t,n,r){let i=e;e.pixelStorei(e.UNPACK_ALIGNMENT,1),e.texSubImage3D(e.TEXTURE_3D,0,0,0,0,n[0],n[1],n[2],i[t.format],i[t.type],r)}function oi(e,t,n,r,i){let a=e;e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,t),k(e,e.TEXTURE_3D,e.NEAREST),e.texStorage3D(e.TEXTURE_3D,1,a[n.internalFormat],r[0],r[1],r[2]),ai(e,n,r,i)}function si(e,t,n,r){let i=t.colormapLabel!==null&&t.colormapLabel!==void 0;if(e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,n),i){k(e,e.TEXTURE_2D,e.NEAREST);let n=me(t)?.lut;if(!n)throw Error(`Label colormap LUT is undefined`);let r=rt(n);e.texImage2D(e.TEXTURE_2D,0,e.RGBA,r.width,r.height,0,e.RGBA,e.UNSIGNED_BYTE,r.data)}else k(e,e.TEXTURE_2D,e.LINEAR),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,256,1,0,e.RGBA,e.UNSIGNED_BYTE,s(t.colormap,t.isColormapInverted));e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_2D,r),k(e,e.TEXTURE_2D,e.LINEAR),!i&&t.colormapNegative&&t.colormapNegative.length>0?e.texImage2D(e.TEXTURE_2D,0,e.RGBA,256,1,0,e.RGBA,e.UNSIGNED_BYTE,s(t.colormapNegative,t.isColormapInverted)):e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,new Uint8Array([0,0,0,0]))}function ci(e,t,n,r,i,a,o,s){let c=M(e);e.useProgram(t.program),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,t.inputTexture),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,t.colormapTexture),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_2D,t.negColormapTexture),e.bindFramebuffer(e.FRAMEBUFFER,t.framebuffer),e.viewport(0,0,t.dimsOut[0],t.dimsOut[1]),N(e,t.vao);let l=t.uniforms;l.intensityVol&&e.uniform1i(l.intensityVol,0),l.colormap&&e.uniform1i(l.colormap,1),l.colormapNeg&&e.uniform1i(l.colormapNeg,2);let u=ce(n,i);l.scl_slope&&e.uniform1f(l.scl_slope,u.slope),l.scl_inter&&e.uniform1f(l.scl_inter,u.intercept),l.cal_min&&e.uniform1f(l.cal_min,u.calMin),l.cal_max&&e.uniform1f(l.cal_max,u.calMax),l.cal_minNeg&&e.uniform1f(l.cal_minNeg,u.mnNeg),l.cal_maxNeg&&e.uniform1f(l.cal_maxNeg,u.mxNeg),l.isAlphaThreshold&&e.uniform1i(l.isAlphaThreshold,u.isAlphaThreshold),l.isColorbarFromZero&&e.uniform1i(l.isColorbarFromZero,u.isColorbarFromZero),l.overlayOpacity&&e.uniform1f(l.overlayOpacity,u.overlayOpacity),l.keepColormapAlpha&&e.uniform1i(l.keepColormapAlpha,o||n.isColormapAlphaKept?1:0),l.mtx&&e.uniformMatrix4fv(l.mtx,!1,r),l.isLabel&&e.uniform1i(l.isLabel,u.isLabel),l.labelMin&&e.uniform1f(l.labelMin,u.labelMin),l.labelWidth&&e.uniform1f(l.labelWidth,u.labelWidth),l.atlasOutline&&e.uniform1f(l.atlasOutline,s?u.atlasOutline:0),ti(e,l,t.modTexture,a);for(let n=0;n<t.dimsOut[2];n++)l.coordZ&&e.uniform1f(l.coordZ,(n+.5)/t.dimsOut[2]),e.framebufferTextureLayer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,t.outputTexture,0,n),e.drawArrays(e.TRIANGLE_STRIP,0,4);e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,null),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,null),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_2D,null),e.activeTexture(e.TEXTURE0+Yr),e.bindTexture(e.TEXTURE_3D,null),P(e,c)}function li(e,t,n,r,i,a){let o=Lr(e)[t.shaderType],s=Jr(e,o),{vao:c,vbo:l}=yt(e),u=e.createTexture(),d=e.createTexture(),f=e.createTexture(),p=e.createFramebuffer();if(!u||!d||!f||!p)throw e.deleteTexture(u),e.deleteTexture(d),e.deleteTexture(f),e.deleteFramebuffer(p),e.deleteBuffer(l),e.deleteVertexArray(c),Error(`orientOverlay: failed to create GL resources`);let m=Y(e,r);return oi(e,u,t,n,i),si(e,a,d,f),{program:o,uniforms:s,vao:c,vbo:l,inputTexture:u,colormapTexture:d,negColormapTexture:f,outputTexture:m,framebuffer:p}}function ui(t,n,r,i,a=1,o=null,s=null,c=!1){if(s=Xr(t,s),!r.dimsRAS)throw Error(`overlay2Texture: nvimageTarget.dimsRAS missing`);if(!n.img)throw Error(`overlay2Texture: image data missing`);let l=[n.hdr.dims[1]??0,n.hdr.dims[2]??0,n.hdr.dims[3]??0],u=[r.dimsRAS[1]??0,r.dimsRAS[2]??0,r.dimsRAS[3]??0],d=ni(n.hdr.datatypeCode),f=n.frame4D??0,p=Ye(n),m=s?s.key:``;if(o&&o.datatypeCode===n.hdr.datatypeCode&&o.shaderType===d.shaderType&&o.frame4D===f&&o.image===n.img&&e(o.dimsIn,l)&&e(o.dimsOut,u)&&o.colormapKey===p){let e=n._dataVersion??0;return o.dataVersion!==e&&(t.activeTexture(t.TEXTURE0),t.bindTexture(t.TEXTURE_3D,o.inputTexture),ai(t,d,l,ii(n,d)),o.dataVersion=e),ei(t,o,s),ci(t,o,n,i,a,s,c,!0),o}ri(t,o);let h={...li(t,d,l,u,ii(n,d),n),dimsIn:l,dimsOut:u,datatypeCode:n.hdr.datatypeCode,frame4D:f,colormapKey:p,image:n.img,dataVersion:n._dataVersion??0,shaderType:d.shaderType,modTexture:s?Q(t,s):null,modDims:s?[...s.dims]:null,modKey:m};return ci(t,h,n,i,a,s,c,!0),h}function di(e,t,n,r,i,a,o,s,c,l,u,d){let f=li(e,t,n,r,i,a);try{return ci(e,{...f,dimsOut:r,modTexture:l},a,o,s,c,u,d),f.outputTexture}finally{e.deleteTexture(f.inputTexture),e.deleteTexture(f.colormapTexture),e.deleteTexture(f.negColormapTexture),e.deleteBuffer(f.vbo),e.deleteVertexArray(f.vao),e.deleteFramebuffer(f.framebuffer)}}function fi(e,t,n,r,i=1,a,o=null,s=null,c=!1){if(o=Xr(e,o),t.hdr.datatypeCode===128||t.hdr.datatypeCode===2304)return Rr(e,t);if(!n.dimsRAS)throw Error(`overlay2Texture: nvimageTarget.dimsRAS missing`);let l=[t.hdr.dims[1]??0,t.hdr.dims[2]??0,t.hdr.dims[3]??0],u=a?[a[0],a[1],a[2]]:[n.dimsRAS[1]??0,n.dimsRAS[2]??0,n.dimsRAS[3]??0],d=ni(t.hdr.datatypeCode),f=ii(t,d),p=s??(o?Q(e,o):null);try{return di(e,d,l,u,f,t,r,i,o,p,c,!0)}finally{!s&&p&&e.deleteTexture(p)}}function pi(e,t,n,r,i,a=1,o=null){o=Xr(e,o);let[s,c,l]=i.volumeDims,u=[],d=o?Q(e,o):null;try{for(let f of i.chunks){let[i,p,m]=f.texOrigin,[h,g,_]=f.texDims,v=[h/s,g/c,_/l],y=[i/s,p/c,m/l];u.push(fi(e,t,n,ye(r,v,y),a,f.texDims,he(o,v,y),d))}}finally{d&&e.deleteTexture(d)}return u}function mi(e,t,n,r,i,a=null,o=null){let s=ni(n);if(s.convertTo)throw Error(`orientChunkToTexture: datatype ${n} needs CPU conversion and is not supported for chunked volumes`);return di(e,s,r,r,new s.TypedArray(t.buffer),i,Ee,0,a,o,!1,!1)}function hi(e,t,n){let[r,i,a]=n,o=e.createFramebuffer();if(!o)throw Error(`readTexture3D: failed to create framebuffer`);e.bindFramebuffer(e.FRAMEBUFFER,o);let s=new Uint8Array(r*i*a*4);for(let n=0;n<a;n++)e.framebufferTextureLayer(e.FRAMEBUFFER,e.COLOR_ATTACHMENT0,t,0,n),e.readPixels(0,0,r,i,e.RGBA,e.UNSIGNED_BYTE,s,n*r*i*4);return e.bindFramebuffer(e.FRAMEBUFFER,null),e.deleteFramebuffer(o),s}function gi(e,t,n,r){let i=hi(e,t,r),a=hi(e,n,r),o=r[0]*r[1]*r[2];for(let e=0;e<o;e++)i[e*4+3]===0&&(a[e*4+3]=0);X(e,n,a,r)}function _i(e){let t=Z.get(e);t&&(e.deleteTexture(t),Z.delete(e));let n=J.get(e);if(n){for(let t of Object.keys(n)){let r=n[t];if(r)try{e.deleteProgram(r)}catch(e){h.warn(`orientOverlay.destroy: failed to delete program`,t,e)}}J.delete(e)}}function vi(e){let t=e.createTexture();if(!t)throw Error(`orientChunkedGL: failed to allocate gradient texture`);return e.bindTexture(e.TEXTURE_3D,t),k(e,e.TEXTURE_3D,e.LINEAR),e.texImage3D(e.TEXTURE_3D,0,e.RGBA8,1,1,1,0,e.RGBA,e.UNSIGNED_BYTE,null),e.bindTexture(e.TEXTURE_3D,null),t}function yi(e,t,n,r=()=>!0,i=null,a=null){let o=t.hdr.datatypeCode;if(o===64)throw Error(`orientChunkedGL: float64 (64) is not supported for chunked volumes`);let s=ie(o);if(s===0)throw Error(`orientChunkedGL: unsupported NIfTI datatype ${o}`);let c=Ae(t,n,e.getParameter(e.MAX_3D_TEXTURE_SIZE),`WebGL`,s,i,a),l=null,u=()=>c.modulation?(l||=Q(e,c.modulation),l):null;return Xe(c,n,r,{uploadRgba:(t,n)=>Vr(e,t,n.texDims),uploadScalar:(n,r,i)=>mi(e,n,o,r.texDims,t,i,u()),computeGradient:(t,n)=>Fr(e,t,[n.texDims[0],n.texDims[1],n.texDims[2]]),emptyGradient:()=>vi(e),dispose:()=>{l&&=(e.deleteTexture(l),null)}},`orientChunkedGL`)}function bi(e,t){et(t,t=>e.deleteTexture(t))}var xi=Tn,Si=`${En}
// Fine-march iteration ceiling. Sized for the maximum sample rate (4) at the
// old one-sample-per-voxel budget of 2048 steps; every loop exits on ray length
// long before this, so the ceiling costs nothing at the common rates.
const int MAX_FINE_STEPS = 8192;

// Step-size opacity correction 1 - (1 - a)^e. e is 1 / sampleRate for every
// full sample, so the common rates skip pow(). Mirrored in wgpu/render.wgsl.
float stepCorrectAlpha(float a, float e) {
  if (abs(e - 1.0) < 1e-4) return a;
  if (abs(e - 0.5) < 1e-4) return 1.0 - sqrt(1.0 - a);
  return 1.0 - pow(1.0 - a, e);
}

uniform mat4 normMtx;
uniform float gradientAmount;
uniform float numVolumes;  // number of loaded volumes (1 = no overlay, 2+ = has overlay)
// 1.0 when this draw is an independent hi-res overlay chunk cube (skip the
// clip-surface/AO/matcap base treatment, composite as a translucent layer);
// 0.0 for normal base/non-chunked draws. (Formerly the unused numPaqd.)
uniform float overlayLayerMode;
// Cross-fade weight in [0,1] for a streaming chunk: the final premultiplied
// color is multiplied by this so a freshly-resident fine chunk dissolves in
// over the coarse floor instead of popping. 1.0 for every non-fading draw.
uniform float fadeAlpha;
uniform float earlyTermination;
// Per-brick source-level voxel dims for the ray-step density (multi-LOD). Equals
// volumeTexDimsFull for single-level/non-chunked draws.
uniform vec3 rayStepTexVox;
// Samples per voxel along the ray in the fine march. Values above 1 oversample
// and converge the ray integral. This does NOT remove concentric "wood grain"
// banding on smooth structures: measured relative ring contrast is flat from 1
// to 4, because the banding is in the integrand rather than in how densely the
// ray samples it. Keep it for integral accuracy, not as an anti-banding knob.
uniform float rayVoxSampleRate;
// 0 = hardware trilinear, 1 = tricubic B-spline reconstruction in the background
// fine pass (mirrored in wgpu/volumeShaderLib.ts + wgpu/render.wgsl). Trilinear is
// only C0, so its slope creases show as a blocky texel staircase along band edges;
// the cubic filter is C2 and removes that. It does not touch the wood-grain rings,
// which survive a C2 reconstruction unchanged.
uniform float cubicFilter;
// Display gamma exponent for the classified RGB (alpha untouched, so the ray's
// occlusion is unchanged). Already inverted on the CPU: the shader does
// pow(rgb, invGamma), where invGamma = 1 / scene.gamma, so gamma > 1 brightens.
// 1.0 is a strict no-op. Mirrors invGamma in wgpu/volumeShaderLib.ts.
uniform float invGamma;
// Multiplier on this brick's step-size opacity exponent, compensating the fact
// that a coarse voxel is not homogeneous (so its true transmittance is lower
// than the homogeneous approximation the step correction assumes). 1.0 is a
// strict no-op and is the default. Mirrors lodOpacityScale in
// wgpu/volumeShaderLib.ts.
uniform float lodOpacityScale;
// The background volume's own \`opacity\`, scaling every background sample's
// alpha. The 2D slice shader honours it as a plain uniform. Here a single
// full-volume draw scales the ACCUMULATED premultiplied result once, after the
// background block: per-sample alpha is an absorption coefficient, so scaling
// it barely moves a ray that saturates anyway, which left the volume opaque for
// every value above the 1/255 early-out. Scaling the accumulation gives the
// linear fade the 2D tiles have, and leaves the depth write and the
// clip-surface shading opacity-independent (as pre-1.0 did). Chunked draws
// cannot do this -- their per-chunk fragments composite with OVER, which is not
// linear in this factor -- so they still scale each sample. Overlays do not use
// it at all: their opacity is baked into the overlay texture's alpha by the
// orient pass. 1.0 is the default and a strict no-op. Mirrors backOpacity in
// wgpu/volumeShaderLib.ts.
uniform float backOpacity;
uniform vec4 clipPlaneColor;
uniform vec4 paqdUniforms;
uniform sampler2D matcap;
uniform sampler3D volumeGradient;
uniform sampler3D overlay;
uniform sampler3D paqd;
uniform sampler2D paqdLut;
uniform sampler3D drawing;
uniform sampler3D drawingLinear;
// Which stencil the overlay and drawing passes estimate their own gradient
// with (LAYER_GRAD_CENTRAL | LAYER_GRAD_BLOB | LAYER_GRAD_SOBEL8). The
// background volume reads a precomputed gradient texture and ignores this.
// Mirrors params.layerGradMode in wgpu/volumeShaderLib.ts.
uniform float layerGradMode;
// Background-volume gradient opacity and silhouette (Fresnel rim), both 0 when
// off. gradientOpacity scales each background sample's alpha by
// magnitude^(gradientOpacity*8) -- the analytic form of the old niivue's
// 192-entry LUT, which sampled exactly that function -- and silhouettePower
// scales it by (1-|dot(normal,rayDir)|)^silhouettePower with a cull above
// 1-silhouettePower. Both read the PRECOMPUTED gradient texture (rgb =
// direction, a = magnitude), so they apply to the background pass only. Mirror
// params.gradientOpacity / params.silhouettePower in wgpu/volumeShaderLib.ts.
uniform float gradientOpacity;
uniform float silhouettePower;
// 1.0 applies the background's step-size opacity correction to the overlay
// pass. Mirrors params.overlayOpacityCorrection in wgpu/volumeShaderLib.ts.
uniform float overlayOpacityCorrection;

// In-shader layer-gradient constants, used by the overlay and drawing passes
// (neither has a precomputed gradient texture the way the background does).
//
// Three estimators, selected at runtime by the layerGradMode uniform, which the
// controller drives through volumeLayerGradientMode / LAYER_GRADIENT_MODE:
//   0 CENTRAL  the legacy 6-tap central difference at a hand-tuned offset
//   1 BLOB     the Gaussian-blob derivative (see layerGradBlob)
//   2 SOBEL8   the 8-corner Sobel the old niivue precomputes with
//
// The rest are shader authoring choices rather than runtime knobs. SIGMA is the
// width, in voxels, of the Gaussian blob the layer is reconstructed with; it is
// the only knob for mode 1, since both tap radii and their weights derive from
// it. DIAGONALS adds the four body-diagonal directions to the three axes (mode
// 1 only). OFFSET is used by mode 0 only, and its non-integer value exploits
// the LINEAR sampler — each tap is a trilinear blend of 8 texels, giving a
// Gaussian-like smoothing for free. EPSILON is the magnitude below which the
// gradient is too small to normalize reliably.
//
// Mirrors the LAYER_GRAD_* block in wgpu/render.wgsl — keep the two in step.
const int LAYER_GRAD_CENTRAL = 0;
const int LAYER_GRAD_BLOB = 1;
const int LAYER_GRAD_SOBEL8 = 2;
const float LAYER_GRAD_SIGMA = 1.0;
const bool LAYER_GRAD_DIAGONALS = true;
const float LAYER_GRAD_OFFSET = 1.5;
const float LAYER_GRAD_EPSILON = 1e-6;
// Weighted scalar projection of a layer's RGBA → f32. Luminance weights on
// RGB distinguish distinct label/channel colors; heavy alpha weight (2.0) makes
// background→layer transitions dominate. Switched from length(rgba) which
// missed label-to-label boundaries when two labels had similar-magnitude
// RGBA vectors (common when labels share alpha=255 and differ only in hue).
float layerScalar(vec4 c) {
  return dot(c, vec4(0.299, 0.587, 0.114, 2.0));
}

// Central difference of tex along one antipodal pair. off is a half-offset in
// full-volume [0,1] units, so the stencil width stays correct for a chunked
// layer (chunk texDims differ from the full volume); chunkTexCoord then maps
// each tap into the chunk texture. Sign: value(+dir) - value(-dir), matching
// the precomputed volume gradient's inward-pointing normals.
float layerPairDiff(sampler3D tex, vec3 p, vec3 off) {
  float a = layerScalar(texture(tex, chunkTexCoord(p + off)));
  float b = layerScalar(texture(tex, chunkTexCoord(p - off)));
  return a - b;
}

// Radial envelope of a Gaussian's derivative. For g(r) = exp(-r^2 / (2 s^2)),
// grad g = -(r / s^2) g(r), so the magnitude goes as r * g(r). The 1 / s^2 is a
// common factor over every direction and the result is normalized, so it is
// dropped. Peaks at r == s, which is where the diagonal shell samples.
float blobWeight(float r, float s) {
  return r * exp(-(r * r) / (2.0 * s * s));
}

// Legacy estimator: a 6-tap central difference at a hand-tuned 1.5-voxel
// offset — three axes, no diagonals. The default, and what NiiVue has always
// drawn.
vec3 layerGradCentral(sampler3D tex, vec3 p) {
  vec3 dv = LAYER_GRAD_OFFSET / volumeTexDimsFull;
  return vec3(
    layerPairDiff(tex, p, vec3(dv.x, 0.0, 0.0)),
    layerPairDiff(tex, p, vec3(0.0, dv.y, 0.0)),
    layerPairDiff(tex, p, vec3(0.0, 0.0, dv.z)));
}

// Gaussian-blob gradient. Treat the layer as a sum of radially symmetric
// Gaussian basis functions rather than a lattice of point samples. That
// reconstruction differentiates analytically — d(f * g) = f * dg — so the
// gradient of the smoothed field is a radially weighted sum of directional
// central differences, with no finite-difference stencil left to hand-tune.
// Every tap radius and weight falls out of LAYER_GRAD_SIGMA. Two shells: the
// axes (whose two same-sign DoG taps at 1 and 2 voxels fold into ONE linear
// fetch, so they cost what the central difference did) and the body diagonals
// (which do not fold, and which buy the isotropy). See the full derivation in
// the layerGradBlob comment in wgpu/render.wgsl.
vec3 layerGradBlob(sampler3D tex, vec3 p) {
  float s = LAYER_GRAD_SIGMA;
  // One voxel in full-volume [0,1] units. Componentwise, so a voxel-space
  // direction stays that direction after the anisotropic texture scaling.
  vec3 vox = 1.0 / volumeTexDimsFull;

  float w1 = blobWeight(1.0, s);
  float w2 = blobWeight(2.0, s);
  float rAx = (w1 + 2.0 * w2) / (w1 + w2);
  float kAx = (w1 + w2) / rAx;
  vec3 ax = rAx * vox;
  vec3 grad = kAx * vec3(
    layerPairDiff(tex, p, vec3(ax.x, 0.0, 0.0)),
    layerPairDiff(tex, p, vec3(0.0, ax.y, 0.0)),
    layerPairDiff(tex, p, vec3(0.0, 0.0, ax.z)));

  if (LAYER_GRAD_DIAGONALS) {
    float rDg = s;
    float kDg = blobWeight(rDg, s) / rDg;
    float u = 1.0 / sqrt(3.0);
    vec3 d0 = vec3(u, u, u);
    vec3 d1 = vec3(u, u, -u);
    vec3 d2 = vec3(u, -u, u);
    vec3 d3 = vec3(u, -u, -u);
    vec3 dg = rDg * vox;
    grad += kDg * (
      d0 * layerPairDiff(tex, p, d0 * dg)
      + d1 * layerPairDiff(tex, p, d1 * dg)
      + d2 * layerPairDiff(tex, p, d2 * dg)
      + d3 * layerPairDiff(tex, p, d3 * dg));
  }
  return grad;
}

// The old niivue's estimator: an 8-corner Sobel, i.e. the four body-diagonal
// antipodal pairs at (+-1,+-1,+-1) voxels and no axis taps at all. The exact
// mirror of the legacy central difference, and the better half of that trade
// (0.68 vs 0.80 degrees mean angular error on an analytic sphere). Upstream it
// runs as a precompute over a 27-tap blur prepass, which this in-shader version
// does not have; see the wgpu/render.wgsl comment for what that costs.
vec3 layerGradSobel8(sampler3D tex, vec3 p) {
  vec3 vox = 1.0 / volumeTexDimsFull;
  vec3 d0 = vec3(1.0, 1.0, 1.0);
  vec3 d1 = vec3(1.0, 1.0, -1.0);
  vec3 d2 = vec3(1.0, -1.0, 1.0);
  vec3 d3 = vec3(1.0, -1.0, -1.0);
  return d0 * layerPairDiff(tex, p, d0 * vox)
    + d1 * layerPairDiff(tex, p, d1 * vox)
    + d2 * layerPairDiff(tex, p, d2 * vox)
    + d3 * layerPairDiff(tex, p, d3 * vox);
}

vec3 layerGrad(sampler3D tex, vec3 p, int mode) {
  if (mode == LAYER_GRAD_SOBEL8) { return layerGradSobel8(tex, p); }
  if (mode == LAYER_GRAD_BLOB) { return layerGradBlob(tex, p); }
  return layerGradCentral(tex, p);
}

// Matcap shade factor from the layer's own gradient at p. Pass a
// LINEARLY-filtered sampler (the drawing pass uses drawingLinear, its
// nearest-filtered texture rebound with LINEAR) so each tap is a trilinear
// blend of 8 texels. Returns vec3(1.0) — no shading — when the gradient is
// degenerate.
vec3 layerShade(sampler3D tex, vec3 p, float amount) {
  vec3 grad = layerGrad(tex, p, int(layerGradMode));
  if (length(grad) <= LAYER_GRAD_EPSILON) { return vec3(1.0); }
  vec3 localNormal = normalize(grad);
  mat3 norm3 = mat3(normMtx);
  vec3 n = norm3 * localNormal;
  // Flip X, not y -- see the long note in wgpu/render.wgsl's layerShade.
  vec2 uv = vec2(-n.x, n.y) * 0.5 + 0.5;
  vec3 mc_rgb = texture(matcap, uv).rgb * (1.0 + (amount / 3.0));
  return mix(vec3(1.0), mc_rgb, amount);
}

// Tricubic B-spline reconstruction in 8 hardware-trilinear fetches
// (Sigg & Hadwiger, GPU Gems 2 ch. 20; Ruijters & Thevenaz formulation). The
// 4x4x4 kernel has non-negative weights only, so each opposed pair of taps
// collapses into one linear fetch at a weighted offset. Approximating, not
// interpolating: it smooths by design, which is the point here. Requires the
// texture to be LINEAR-filtered, which the orient prepass already guarantees.
//
// Support reaches 2 texels either side of the sample, so a CHUNKED volume needs
// a brick halo of at least 2 or brick faces read past their owned data and seam.
// See VolumeRenderConfig.isCubicInterpolation.
//
// coord is already in THIS texture's [0,1] space (post chunkTexCoord).
vec4 sampleTricubic(sampler3D tex, vec3 coord) {
  vec3 dims = vec3(textureSize(tex, 0));
  vec3 grid = coord * dims - 0.5;
  vec3 idx = floor(grid);
  vec3 f = grid - idx;
  vec3 g = 1.0 - f;
  vec3 w0 = (1.0 / 6.0) * g * g * g;
  vec3 w1 = 2.0 / 3.0 - 0.5 * f * f * (2.0 - f);
  vec3 w2 = 2.0 / 3.0 - 0.5 * g * g * (2.0 - g);
  vec3 w3 = (1.0 / 6.0) * f * f * f;
  vec3 s0 = w0 + w1;
  vec3 s1 = w2 + w3;
  vec3 inv = 1.0 / dims;
  vec3 h0 = inv * ((w1 / s0) - 0.5 + idx);
  vec3 h1 = inv * ((w3 / s1) + 1.5 + idx);
  vec4 c000 = texture(tex, vec3(h0.x, h0.y, h0.z));
  vec4 c100 = texture(tex, vec3(h1.x, h0.y, h0.z));
  c000 = mix(c100, c000, s0.x);
  vec4 c010 = texture(tex, vec3(h0.x, h1.y, h0.z));
  vec4 c110 = texture(tex, vec3(h1.x, h1.y, h0.z));
  c010 = mix(c110, c010, s0.x);
  c000 = mix(c010, c000, s0.y);
  vec4 c001 = texture(tex, vec3(h0.x, h0.y, h1.z));
  vec4 c101 = texture(tex, vec3(h1.x, h0.y, h1.z));
  c001 = mix(c101, c001, s0.x);
  vec4 c011 = texture(tex, vec3(h0.x, h1.y, h1.z));
  vec4 c111 = texture(tex, vec3(h1.x, h1.y, h1.z));
  c011 = mix(c111, c011, s0.x);
  c001 = mix(c011, c001, s0.y);
  return mix(c001, c000, s0.z);
}

struct RayResult {
  vec4 color;
  vec4 firstHit;
  float farthest;
};

// Shared fast+fine ray-march for overlay and drawing textures. Samples are
// remapped through chunkTexCoord so a chunked layer (drawing) reads its
// per-chunk texture; for non-chunked layers chunkTexCoord is the identity.
// clipMode: 0 = ignore clip plane; 1 = solid clip (keep only [clipLo,clipHi]);
// 2 = cutaway clip (skip [clipLo,clipHi]). Lets the optional overlay passes be
// clipped with the base when clipPlaneOverlay is set, matching the background.
bool clipPassSkip(float sampleA, float clipLo, float clipHi, float clipMode) {
    if (clipMode < 0.5) { return false; }
    bool inRange = (sampleA >= clipLo) && (sampleA <= clipHi);
    if (clipMode < 1.5) { return !inRange; } // solid: drop samples outside
    return inRange;                          // cutaway: drop samples inside
}

// A max projection shows the base volume's brightest sample in its colormap
// colour, as the slices do: alpha rises to the brightest channel, so a LUT whose
// opacity peaks below 1 (gray's 128) does not dim white bone to grey.
vec4 mipPremultiplied(vec3 rgb, float a) {
    rgb = min(rgb, vec3(1.0));
    return vec4(rgb, max(a, max(rgb.r, max(rgb.g, rgb.b))));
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
RayResult rayMarchPass(
    sampler3D tex, vec3 start, vec3 dir, float len,
    vec4 deltaDir, vec4 deltaDirFast,
    float ran, float earlyTermination,
    float clipLo, float clipHi, float clipMode,
    float shadeAmount,
    // Display-gamma exponent for this layer's classified colour. Intensity-
    // derived layers pass invGamma; the drawing layer passes 1.0, because its
    // colours are categorical label swatches, not brightness.
    float gammaExp,
    // Step-size opacity exponent (see stepCorrectAlpha); 1.0 leaves alpha as is.
    float alphaExp, bool mip
) {
    RayResult result;
    result.color = vec4(0.0);
    result.firstHit = vec4(0.0, 0.0, 0.0, 2.0 * len);
    result.farthest = 0.0;

    float stepSize = deltaDir.w;
    vec4 samplePos = vec4(start + dir * (stepSize * ran), stepSize * ran);
    vec4 samplePosStart = samplePos;
    // The skip probes one stride PAST the segment end (see fastLimit in main).
    float fastLimit = len + deltaDirFast.w;

    // Fast pass
    for (int j = 0; j < 1024; j++) {
        if (samplePos.a > fastLimit) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDirFast; continue; }
        float alpha = texture(tex, chunkTexCoord(samplePos.xyz)).a;
        if (alpha >= 0.01) { break; }
        samplePos += deltaDirFast;
    }
    if (samplePos.a > fastLimit) { return result; }

    samplePos -= deltaDirFast;
    if (samplePos.a < 0.0) { samplePos = samplePosStart; }
    // Put the fine march back on the ray's deterministic lattice; the 1.9-voxel
    // fast stride would otherwise set its phase from the depth of the first hit.
    float snapped = snapToSampleLattice(samplePos.a, ran, stepSize);
    samplePos = vec4(start + dir * snapped, snapped);

    // Fine pass
    for (int i = 0; i < MAX_FINE_STEPS; i++) {
        if (samplePos.a > len) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDir; continue; }
        vec4 colorSample = texture(tex, chunkTexCoord(samplePos.xyz));
        if (colorSample.a >= 0.01) {
            if (result.firstHit.a > len) {
                result.firstHit = samplePos;
            }
            result.farthest = samplePos.a;
            vec3 rgb = applyGamma(colorSample.rgb, gammaExp);
            if (shadeAmount > 0.0) {
                // colorSample.rgb is straight (non-premultiplied) here, so
                // clamping the lit colour to 1.0 keeps the premultiplied
                // product below alpha once it is multiplied in.
                rgb = min(rgb * layerShade(tex, samplePos.xyz, shadeAmount), vec3(1.0));
            }
            float a = stepCorrectAlpha(colorSample.a, alphaExp);
            vec4 premultiplied = vec4(rgb * a, a);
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
RayResult rayMarchPaqd(
    sampler3D tex, sampler2D lut,
    vec3 start, vec3 dir, float len,
    vec4 deltaDir, vec4 deltaDirFast,
    float ran, float earlyTermination,
    vec4 paqdUni,
    float clipLo, float clipHi, float clipMode,
    bool mip
) {
    RayResult result;
    result.color = vec4(0.0);
    result.firstHit = vec4(0.0, 0.0, 0.0, 2.0 * len);
    result.farthest = 0.0;

    ivec3 texDims = textureSize(tex, 0);
    vec3 texDimsF = vec3(texDims);
    float stepSize = deltaDir.w;
    vec4 samplePos = vec4(start + dir * (stepSize * ran), stepSize * ran);
    vec4 samplePosStart = samplePos;
    // The skip probes one stride PAST the segment end (see fastLimit in main).
    float fastLimit = len + deltaDirFast.w;

    // Fast pass: skip until prob1 > easing threshold t0
    float t0 = paqdUni[0];
    for (int j = 0; j < 1024; j++) {
        if (samplePos.a > fastLimit) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDirFast; continue; }
        // chunkTexCoord remaps into the per-chunk PAQD texture (identity when not chunked).
        ivec3 coord = clamp(ivec3(chunkTexCoord(samplePos.xyz) * texDimsF), ivec3(0), texDims - 1);
        vec4 raw = texelFetch(tex, coord, 0);
        if (raw.b > t0) { break; }
        samplePos += deltaDirFast;
    }
    if (samplePos.a > fastLimit) { return result; }

    samplePos -= deltaDirFast;
    if (samplePos.a < 0.0) { samplePos = samplePosStart; }
    // Put the fine march back on the ray's deterministic lattice; the 1.9-voxel
    // fast stride would otherwise set its phase from the depth of the first hit.
    float snapped = snapToSampleLattice(samplePos.a, ran, stepSize);
    samplePos = vec4(start + dir * snapped, snapped);

    // Fine pass: decode and accumulate PAQD colors
    for (int i = 0; i < MAX_FINE_STEPS; i++) {
        if (samplePos.a > len) { break; }
        if (clipMode > 0.5 && clipMode < 1.5 && samplePos.a > clipHi) { break; }
        if (clipPassSkip(samplePos.a, clipLo, clipHi, clipMode)) { samplePos += deltaDir; continue; }
        ivec3 coord = clamp(ivec3(chunkTexCoord(samplePos.xyz) * texDimsF), ivec3(0), texDims - 1);
        vec4 raw = texelFetch(tex, coord, 0);
        float prob1 = raw.b;
        float prob2 = raw.a;
        float total = prob1 + prob2;
        if (total > 0.004) {
            int idx1 = int(round(raw.r * 255.0));
            int idx2 = int(round(raw.g * 255.0));
            vec4 c1 = texelFetch(lut, ivec2(clamp(idx1, 0, 255), 0), 0);
            vec4 c2 = texelFetch(lut, ivec2(clamp(idx2, 0, 255), 0), 0);
            float w = prob2 / total;
            vec3 rgb = mix(c1.rgb, c2.rgb, w);
            float alpha = paqdEaseAlpha(prob1, paqdUni);
            if (alpha >= 0.01) {
                if (result.firstHit.a > len) {
                    result.firstHit = samplePos;
                }
                result.farthest = samplePos.a;
                vec4 premultiplied = vec4(rgb * alpha, alpha);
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
void depthAwareMix(
    inout vec4 colAcc, RayResult result,
    float backNearest, inout float fragDepth, float depthFactor,
    bool mip
) {
    if (result.color.a <= 0.001) { return; }
    // Maximum projection: the layers combine by the same max operation that
    // built each layer's own accumulation, so depth-weighted mixing (which
    // assumes OVER) does not apply. Depth still tracks the nearest hit.
    if (mip) {
        colAcc = max(colAcc, result.color);
        fragDepth = min(fragDepth, frac2ndc(result.firstHit.xyz));
        return;
    }
    float mixFactor = result.color.a;
    if (colAcc.a <= 0.0) {
        mixFactor = 1.0;
    } else if (result.farthest > backNearest) {
        float dx = min((result.farthest - backNearest) / 0.5, 1.0);
        dx = colAcc.a * pow(dx, depthFactor);
        mixFactor *= 1.0 - dx;
    }
    colAcc = vec4(mix(colAcc.rgb, result.color.rgb, mixFactor), max(colAcc.a, result.color.a));
    float passDepth = frac2ndc(result.firstHit.xyz);
    fragDepth = min(fragDepth, passDepth);
}

float distance2Plane(vec4 samplePos, vec4 clipPlane) {
  // treat clipPlane.a > 1 as "no clip" sentinel
  if (clipPlane.a > 1.0) {
    return 1000.0;
  }
  vec3 n = clipPlane.xyz;
  const float EPS = 1e-6;
  float nlen = length(n);
  if (nlen < EPS) {
    return 1000.0; // invalid plane normal
  }
  // signed plane value: dot(n, p-0.5) + a
  float signedDist = dot(n, samplePos.xyz - 0.5) - clipPlane.a;
  // perpendicular (Euclidean) distance is |signedDist| / |n|
  return abs(signedDist) / nlen;
}

// One layer-stack sample at a plane hit, blended in the order the 2D tiles use
// (see gl/sliceShader.ts). Returns PREMULTIPLIED rgba; alpha 0 means the plane
// is transparent here, so whatever lies behind it shows through. Mirrors
// sampleSlice in wgpu/render.wgsl -- keep the two in step.
// isLayer is the independent hi-res overlay cube draw: the bound texture is a
// LAYER, not the background, and the orient pass has already baked its opacity
// into the alpha -- so take the sample's own alpha rather than the background
// volume's own opacity, which that draw passes as 1.
vec4 sampleSlice(vec3 pos, bool isLayer) {
  vec3 volCoord = chunkTexCoord(pos);
  vec4 bg = texture(volume, volCoord);
  // Exactly the 2D tiles' rule (gl/sliceShader.ts): the volume's own opacity,
  // with a voxel the colormap made fully transparent knocked out only under
  // isAlphaClipDark. Off, a plane is a solid slab and the nearest one wins,
  // which is what 0.6 always drew; on, only tissue is drawn and the planes
  // behind it show through.
  float a = backOpacity;
  if (isAlphaClipDark > 0.5 && bg.a == 0.0) { a = 0.0; }
  // A layer carries its own baked opacity, and 2D clips dark on the background
  // only.
  if (isLayer) { a = bg.a; }
  vec3 rgb = applyGamma(bg.rgb, invGamma);
  if (HAS_OVERLAY && textureSize(overlay, 0).x > 2) {
    vec4 ov = texture(overlay, volCoord);
    float oa = a + ov.a * (1.0 - a);
    if (oa > 0.0) {
      rgb = mix(rgb, applyGamma(ov.rgb, invGamma), ov.a / oa);
      a = oa;
    }
  }
  if (HAS_PAQD && textureSize(paqd, 0).x > 2) {
    ivec3 pDims = textureSize(paqd, 0);
    // Nearest for BOTH the label indices and the probabilities. The 2D tiles
    // sample the probabilities linearly, but this texture is NEAREST-filtered,
    // so a linear tap would silently be nearest and drift from WebGPU.
    vec4 raw = texelFetch(paqd, clamp(ivec3(volCoord * vec3(pDims)), ivec3(0), pDims - 1), 0);
    float total = raw.b + raw.a;
    if (total > 0.004) {
      vec4 c1 = texelFetch(paqdLut, ivec2(clamp(int(round(raw.r * 255.0)), 0, 255), 0), 0);
      vec4 c2 = texelFetch(paqdLut, ivec2(clamp(int(round(raw.g * 255.0)), 0, 255), 0), 0);
      vec3 prgb = mix(c1.rgb, c2.rgb, raw.a / total);
      float palpha = paqdEaseAlpha(raw.b, paqdUniforms);
      if (palpha > 0.0) {
        float na = palpha + a * (1.0 - palpha);
        rgb = mix(rgb, prgb, palpha / max(na, 0.001));
        a = na;
      }
    }
  }
  if (HAS_DRAWING && textureSize(drawing, 0).x > 2) {
    ivec3 dDims = textureSize(drawing, 0);
    vec4 dc = texelFetch(drawing, clamp(ivec3(volCoord * vec3(dDims)), ivec3(0), dDims - 1), 0);
    if (dc.a > 0.0) {
      rgb = mix(rgb, dc.rgb, dc.a);
      a = max(a, dc.a);
    }
  }
  return vec4(rgb * a, a);
}

void main() {
  vec3 rayStart = vColor;
  vec3 start = GetFrontPosition(rayStart);
  vec3 backPosition = GetBackPosition(rayStart);
  vec3 dirVec = backPosition - start;
  float len = length(dirVec);
  if (!(len > 0.0) || len > 3.0) {
    discard;
  }
  vec3 dir = dirVec / len;
  // Step size is per-voxel of this brick's source level (rayStepTexVox); equals
  // volumeTexDimsFull for non-chunked/single-level draws, coarser for multi-LOD
  // bricks so each steps at its own resolution. rayVoxSampleRate subdivides that
  // step further to keep the march above the reconstruction's Nyquist rate.
  vec3 texVox = rayStepTexVox * max(rayVoxSampleRate, 1.0);
  float lenVox = length(dirVec * texVox);
  if (lenVox < 0.5) {
    discard;
  }
  // Opacity (step-size) correction: a coarse multi-LOD brick takes fewer samples
  // along the ray, so without this it accumulates less alpha and renders dimmer —
  // a brightness seam at LOD boundaries. Rescale per-sample alpha to a fixed
  // reference density, the finest level at one sample per voxel, so brightness is
  // independent of both the brick's level and rayVoxSampleRate.
  float fineLenVox = length(dirVec * volumeTexDimsFull);
  // refPerLen converts a ray-length thickness into reference steps (the finest
  // level at one sample per voxel). A coarse multi-LOD brick owns longer slabs
  // and needs its alpha scaled up; oversampling owns shorter ones and needs it
  // scaled down. Both directions are correct, so this is not clamped -- only
  // guarded away from zero for the pow() below.
  float refPerLen = max(fineLenVox, 1e-6) / max(len, 1e-6);
  // Save original ray for overlay passes (overlay ignores clip planes)
  vec3 origStart = start;
  float origLen = len;
  // Handle clip plane color (negative alpha means color plane is inside volume)
  vec4 clipPlaneColorX = clipPlaneColor;
  if (clipPlaneColorX.a < 0.0) {
    clipPlaneColorX.a = 0.0;
  }
  bool chunkedDraw = CHUNKED && any(lessThan(chunkSubSize, vec3(0.999)));
  // Independent hi-res overlay cube draw: composite as a flat translucent layer
  // over the base. Skip the opaque clip-surface treatment (AO, clip plane
  // colour) and matcap lighting; still respect clip-plane ray trimming.
  bool overlayMode = CHUNKED && overlayLayerMode > 0.5;
  // Maximum-intensity projection: every pass takes a component-wise max of the
  // premultiplied sample instead of compositing OVER, and no pass may early-
  // terminate (the maximum can lie anywhere along the ray).
  bool mip = IS_MIP && isRenderMode(RENDER_MODE_MAXIMUM);
  // --- Orthogonal slices (VOLUME_RENDER_MODE.SLICES) ---
  // No march: intersect the ray with the three crosshair planes and composite
  // the hits front to back. start/dir/len already come from this chunk's own
  // cube, so a chunked draw needs nothing extra. Mirrors the block in
  // wgpu/render.wgsl -- keep the two in step.
  if (IS_SLICES && isRenderMode(RENDER_MODE_SLICES)) {
    const float NO_HIT = 1e20;
    vec3 t = vec3(NO_HIT);
    for (int k = 0; k < 3; k++) {
      if (abs(dir[k]) < 1e-8) { continue; }
      float tk = (sliceFrac[k] - start[k]) / dir[k];
      // Half-open [0, len): a hit on a chunk's exit face belongs to the next
      // chunk along the ray, not to both. The two cubes compute that boundary
      // from different ends, so the rule is only exact up to rounding -- which
      // never bites, because a crosshair plane sits at a voxel CENTRE fraction
      // and a chunk face sits on a voxel boundary.
      if (tk >= 0.0 && tk < len) { t[k] = tk; }
    }
    // Sorting network, nearest first.
    if (t.x > t.y) { float s = t.x; t.x = t.y; t.y = s; }
    if (t.y > t.z) { float s = t.y; t.y = t.z; t.z = s; }
    if (t.x > t.y) { float s = t.x; t.x = t.y; t.y = s; }
    vec4 acc = vec4(0.0);
    vec3 firstHit = vec3(0.0);
    bool hasHit = false;
    for (int i = 0; i < 3; i++) {
      if (t[i] >= NO_HIT) { break; }
      vec3 pos = start + dir * t[i];
      vec4 c = sampleSlice(pos, overlayMode);
      if (c.a > 0.0) {
        if (!hasHit) { hasHit = true; firstHit = pos; }
        acc += (1.0 - acc.a) * c;
        if (acc.a > 0.999) { break; }
      }
    }
    if (!hasHit) {
      discard;
    }
    FragColor = acc * fadeAlpha;
    gl_FragDepth = frac2ndc(firstHit);
    return;
  }
  float stepSize = len / lenVox;
  vec4 deltaDir = vec4(dir * stepSize, stepSize);
  float localGradientAmount = overlayMode ? 0.0 : gradientAmount;
  vec2 sampleRange = vec2(0.0, len);
  bool cutaway = IS_CUTAWAY && isClipCutaway > 0.5;
  bool hasClip = false;
  if (HAS_CLIP) {
    for (int i = 0; i < MAX_CLIP_PLANES; i++) {
      clipSampleRange(dir, vec4(start, 0.0), clipPlanes[i], sampleRange, hasClip);
    }
  }
  bool isClip = HAS_CLIP && ((sampleRange.x > 0.0) || ((sampleRange.y < len) && (sampleRange.y > 0.0)));
  // Check if clip plane configuration eliminates background entirely
  bool skipBackground = false;
  if (cutaway) {
    if (hasClip && sampleRange.x <= 0.0 && sampleRange.y >= len) {
      skipBackground = true;
    }
  } else {
    if (sampleRange.x >= sampleRange.y) {
      skipBackground = true;
    }
  }
  // A fully transparent background contributes no colour, so marching it would
  // only cost time and still claim the depth buffer and the clip surface.
  if (backOpacity < (1.0 / 255.0)) {
    skipBackground = true;
  }
  // Shared values for all passes. Keep samples on a centered full-volume
  // lattice so adjacent chunks do not reset the ray phase at their seams.
  float origRan = raySamplePhase(origStart, stepSize);
  float ran = origRan;
  float stepSizeFast = stepSize * 1.9 * max(rayVoxSampleRate, 1.0);
  vec4 deltaDirFast = vec4(dir * stepSizeFast, stepSizeFast);
  float localEarlyTermination = chunkedDraw ? 1.0 : earlyTermination;
  // --- Background passes ---
  vec4 colAcc = vec4(0.0);
  vec4 firstHit = vec4(0.0, 0.0, 0.0, 2.0 * origLen);
  bool bgHasHit = false;
  float fragDepth = 0.9999;
  float clipOffset = 0.0;
  bool clipSurfaceHit = false;
  if (!skipBackground) {
    if (!cutaway && isClip && !overlayMode) {
      clipOffset = sampleRange.x;
      start += dir * sampleRange.x;
      len = sampleRange.y - sampleRange.x;
      float alpha = texture(volume, chunkTexCoord(start.xyz)).a;
      float alpha1 = texture(volume, chunkTexCoord(start.xyz - deltaDir.xyz)).a;
      if ((alpha > 0.01) && (alpha1 > 0.01)) {
        clipSurfaceHit = true;
      }
    }
    ran = raySamplePhase(start, stepSize);
    vec4 samplePos = vec4(start + dir * (stepSize * ran), stepSize * ran);
    // --- Background Fast Pass ---
    // The skip probes one stride PAST the segment end. Without this a chunk
    // whose only material lies in the last <1 fast stride never registers a
    // hit, so the whole cube contributes nothing and its exit face draws as a
    // dark line -- the seam grid at chunk / floor-cube boundaries. Probing past
    // the face reads halo (or clamp-to-edge) texels, which is safe: it can only
    // ever cause a false HIT, and the fine march that follows is still clipped
    // to [0, len], so an over-eager probe costs a few empty samples and changes
    // no output.
    float fastLimit = len + stepSizeFast;
    vec4 samplePosStart = samplePos;
    for (int j = 0; j < 1024; j++) {
      if (samplePos.a > fastLimit) { break; }
      if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
        samplePos += deltaDirFast;
        continue;
      }
      float alpha = texture(volume, chunkTexCoord(samplePos.xyz)).a;
      if (alpha >= 0.01) {
        break;
      }
      samplePos += deltaDirFast;
    }
    if (samplePos.a > fastLimit) {
      // Background fast pass found nothing — use clip plane color as fallback
      if (isClip && !chunkedDraw) {
        float clipAlpha = clipPlaneColorX.a;
        colAcc = vec4(clipPlaneColorX.rgb * clipAlpha, clipAlpha);
      }
    } else {
      // Background fast pass found something
      if (cutaway && isClip && !overlayMode) {
        float dx = abs(sampleRange.x - samplePos.a);
        float dx2 = abs(sampleRange.y - samplePos.a);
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
      // 1.9-voxel fast stride would otherwise set its phase from the depth of
      // the first hit.
      float snappedBg = snapToSampleLattice(samplePos.a, ran, stepSize);
      samplePos = vec4(start + dir * snappedBg, snappedBg);
      // --- Background Fine Pass ---
      // Each sample owns the slab [bLo, bHi) it is the midpoint of, clipped to
      // this brick's segment. The slabs therefore tile [0, len] EXACTLY, so a
      // brick contributes the optical depth of the ray length it actually owns
      // no matter where its sample lattice falls. Attributing a fixed stepSize
      // per sample instead only tiles when neighbouring bricks share a lattice;
      // at a LOD interface the step-D and step-2D lattices do not nest and the
      // boundary gains or loses up to ~1.5 fine steps of material -- the bright
      // and dark seams along level boundaries.
      float bLo = (snappedBg <= stepSize) ? 0.0 : max(snappedBg - 0.5 * stepSize, 0.0);
      mat3 norm3 = mat3(normMtx);
      // Three features read the precomputed gradient texture, and NONE of them
      // is on by default. Hoisted out of the loop because all three terms are
      // uniform over the draw (localGradientAmount is settled by the fast pass
      // above), so the branch is fully coherent -- every fragment takes the
      // same side. Skipping the fetch + normalize + matcap tap when they are
      // all off measures ~20% of the render. Mirrored in wgpu/render.wgsl.
      bool needsGradient = NEEDS_GRADIENT && ((localGradientAmount > 0.0) || (gradientOpacity > 0.0) || (silhouettePower > 0.0));
      for (int fi = 0; fi < MAX_FINE_STEPS; fi++) {
        if (bLo >= len) { break; }
        // Clipped to len, so the final sample covers the trailing sliver past
        // the last lattice point; it reads into the halo, which exists for it.
        float bHi = min(samplePos.a + 0.5 * stepSize, len);
        float slab = max(bHi - bLo, 0.0);
        bLo = bHi;
        if (cutaway && isClip && samplePos.a >= sampleRange.x && samplePos.a <= sampleRange.y) {
          samplePos += deltaDir;
          continue;
        }
        vec3 volCoord = chunkTexCoord(samplePos.xyz);
        // Fine pass only. The fast skip pass stays trilinear: it only needs a
        // coarse alpha test, so paying 8 fetches there would be waste.
        vec4 colorSample = (CUBIC && cubicFilter > 0.5)
          ? sampleTricubic(volume, volCoord)
          : texture(volume, volCoord);
        // Chunked draws only -- see the scaling note after this block. A MIP
        // sample's colour ignores its alpha, so MIP scales the result instead.
        if (chunkedDraw && !mip) {
          colorSample.a *= backOpacity;
        }
        if (colorSample.a >= 0.01) {
          if (!bgHasHit) {
            bgHasHit = true;
            firstHit = samplePos;
          }
          // Identity defaults, so the branch below is the only thing that has
          // to know about the gradient: a magnitude of 1 is a no-op in the
          // gradient-opacity pow(), and localNormal is read only under
          // silhouettePower > 0, which implies needsGradient.
          float gradMagnitude = 1.0;
          vec3 localNormal = vec3(0.0);
          vec3 finalRGB = applyGamma(colorSample.rgb, invGamma);
          if (needsGradient) {
            vec4 gradSample = texture(volumeGradient, volCoord);
            gradMagnitude = gradSample.a;
            // Guarded normalize: the precompute writes 0.5 (a zero vector once
            // decoded) wherever the data is flat, and normalize(0) is undefined
            // -- which would poison the matcap lookup and, below, the silhouette
            // dot. The guarded form leaves both defined.
            vec3 gradVec = gradSample.rgb * 2.0 - 1.0;
            localNormal = gradVec / max(length(gradVec), 1e-6);
            float lightingAmount = localGradientAmount;
            if (lightingAmount > 0.0) {
              vec3 n = norm3 * localNormal;
              // See layerShade() for why x is flipped, not y.
              vec2 uv = vec2(-n.x, n.y) * 0.5 + 0.5;
              vec3 mc_rgb = texture(matcap, uv).rgb * (1.0 + (lightingAmount / 3.0));
              finalRGB *= mix(vec3(1.0), mc_rgb, lightingAmount);
            }
          }
          // Step-size correction compensates a coarse brick's sparser sampling
          // in an OVER accumulation. A max projection reads each sample
          // independently, so correcting it would brighten coarse bricks
          // instead of matching them.
          float correctedA = mip ? colorSample.a : stepCorrectAlpha(colorSample.a, max(slab * refPerLen, 1e-3) * lodOpacityScale);
          // Gradient opacity: scale alpha by the gradient magnitude raised to
          // gradientOpacity*8. This is the analytic form of the old niivue's
          // 192-entry LUT, which held exactly pow(i/191, opacity*8) -- so there
          // is no table to upload and 0 is a no-op by construction
          // (pow(m, 0) == 1) rather than by a special case. Homogeneous interior
          // has magnitude ~0 and fades out; edges keep their alpha.
          if (gradientOpacity > 0.0) {
            correctedA *= pow(gradMagnitude, gradientOpacity * 8.0);
          }
          // Silhouette: fade material whose surface faces the camera and keep
          // material seen edge-on, so a surface reads as a rim. The hard cull
          // above 1-silhouettePower is what opens the interior at higher settings.
          if (silhouettePower > 0.0) {
            float viewAlign = abs(dot(localNormal, dir));
            correctedA *= pow(1.0 - viewAlign, silhouettePower);
            if (viewAlign > 1.0 - silhouettePower) { correctedA = 0.0; }
          }
          if (mip) {
            // Gradient opacity and silhouette scale a MIP sample by their factor.
            colAcc = max(colAcc, mipPremultiplied(finalRGB, colorSample.a) * (correctedA / colorSample.a));
          } else {
            vec4 premultiplied = vec4(finalRGB * correctedA, correctedA);
            colAcc = (1.0 - colAcc.a) * premultiplied + colAcc;
            if (colAcc.a > localEarlyTermination) { break; }
          }
        }
        samplePos += deltaDir;
      }
      // Clip surface ambient occlusion
      if (clipSurfaceHit) {
        float min1 = 1000.0;
        float min2 = 1000.0;
        vec4 firstHit1 = firstHit - deltaDir;
        for (int ci = 0; ci < MAX_CLIP_PLANES; ci++) {
          float d = distance2Plane(firstHit1, clipPlanes[ci]);
          if (d < min1) {
            min2 = min1;
            min1 = d;
          } else if (d < min2) {
            min2 = d;
          }
        }
        float thresh = 1.2 * stepSize;
        if (cutaway && min2 < thresh && sampleRange.x > 0.0) {
          if (abs(sampleRange.x - firstHit.a) > (2.0 * thresh) && abs(sampleRange.y - firstHit.a) > (2.0 * thresh)) {
            min2 = thresh;
          }
        }
        const float aoFrac = 0.5;
        float factor = (1.0 - aoFrac) + aoFrac * clamp(min2 / thresh, 0.0, 1.0);
        colAcc.rgb *= factor;
      }
      if (clipSurfaceHit && clipPlaneColor.a < 0.0) {
        colAcc.rgb = mix(colAcc.rgb, clipPlaneColorX.rgb, abs(clipPlaneColor.a));
      }
      // If fine pass produced nothing, use clip plane color as fallback
      if (colAcc.a <= 0.001 || !bgHasHit) {
        if (isClip && !chunkedDraw) {
          float clipAlpha = clipPlaneColorX.a;
          colAcc = vec4(clipPlaneColorX.rgb * clipAlpha, clipAlpha);
        }
      } else {
        fragDepth = frac2ndc(firstHit.xyz);
      }
    }
  }
  // Scale the ACCUMULATED background once, not each sample. Per-sample alpha is
  // an absorption coefficient: scaling it barely moves the accumulated alpha of
  // a ray that saturates anyway, so the volume stayed opaque for every
  // backOpacity above 1/255. colAcc is premultiplied, so this scales colour and
  // alpha together -- a linear fade, matching the pre-1.0 behaviour. Applied
  // before the overlay passes so overlays are not dimmed with the background.
  // Only for a single full-volume draw. A chunked draw emits one fragment per
  // chunk cube and those are composited with OVER, which is not linear in this
  // factor: scaling each chunk under-occludes the chunks behind it, so the fade
  // compounds with the number of chunks a ray crosses (4 chunks at 0.5 render
  // near-opaque). Chunked volumes therefore keep the per-sample behaviour until
  // the chunk cubes can be composited into a tile and scaled once.
  // MAX blending is linear in a scale, so a chunked MIP scales exactly too.
  if (!chunkedDraw || mip) {
    colAcc *= backOpacity;
  }
  // --- Optional passes. By default overlays ignore the clip plane (march the
  // full original ray); when clipPlaneOverlay is set they are clipped with the
  // base: solid clip keeps [sampleRange.x, sampleRange.y], cutaway skips it. ---
  float backNearest = clipOffset + firstHit.a;
  float depthFactor = 0.3;
  // Gate on hasClip (clip plane active), not isClip (chunk straddles the plane):
  // a chunked cube wholly on the removed side has sampleRange == (0,0) and
  // isClip == false, which left the overlay unclipped and leaking through the
  // clipped-away region. hasClip + the solid range covers every case.
  bool clipOverlay = (clipPlaneOverlay > 0.5) && hasClip;
  float ovClipMode = clipOverlay ? (cutaway ? 2.0 : 1.0) : 0.0;
  float ovClipLo = sampleRange.x;
  float ovClipHi = sampleRange.y;
  // Overlay pass. Overlays carry no precomputed gradient texture (the combined
  // overlay texture is rebuilt whenever any overlay changes, e.g. an opacity
  // drag, so a cached gradient would thrash), so lighting comes from the
  // in-shader stencil — per sample, since an overlay stack is translucent.
  if (HAS_OVERLAY && textureSize(overlay, 0).x > 2) {
    // Same reference density as the background: one sample per finest voxel.
    // MIP reads each sample independently, so it takes no correction.
    float ovAlphaExp = (overlayOpacityCorrection > 0.5 && !mip) ? stepSize * refPerLen : 1.0;
    RayResult result = rayMarchPass(overlay, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, localEarlyTermination, ovClipLo, ovClipHi, ovClipMode, gradientAmount, invGamma, ovAlphaExp, mip);
    depthAwareMix(colAcc, result, backNearest, fragDepth, depthFactor, mip);
  }
  // PAQD pass (raw data with GPU-side LUT lookup + easing)
  if (HAS_PAQD && textureSize(paqd, 0).x > 2) {
    RayResult result = rayMarchPaqd(paqd, paqdLut, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, localEarlyTermination, paqdUniforms, ovClipLo, ovClipHi, ovClipMode, mip);
    depthAwareMix(colAcc, result, backNearest, fragDepth, depthFactor, mip);
  }
  // Drawing pass (nearest-neighbor sampling — NEAREST filter set by CPU)
  if (HAS_DRAWING && textureSize(drawing, 0).x > 2) {
    RayResult result = rayMarchPass(drawing, origStart, dir, origLen, deltaDir, deltaDirFast, origRan, localEarlyTermination, ovClipLo, ovClipHi, ovClipMode, 0.0, 1.0, 1.0, mip);
    // Matcap lighting at FIRST HIT only (unlike the overlay, which shades every
    // sample): a drawing is a label mask read as an opaque surface, so one
    // shade for the whole ray is both correct and far cheaper. The gradient is
    // taken through drawingLinear — the same texture rebound with LINEAR
    // filtering, since the ray-march itself samples it NEAREST.
    if (result.color.a > 0.001 && gradientAmount > 0.0) {
      vec3 shade = layerShade(drawingLinear, result.firstHit.xyz, gradientAmount);
      // result.color is premultiplied (rgb = actualColor * alpha).
      // Clamp to alpha so the shade (which can exceed 1.0 via the matcap
      // brighten) can't push rgb > alpha and break the premultiplied-alpha
      // invariant that depthAwareMix and framebuffer blending assume.
      result.color.rgb = min(result.color.rgb * shade, vec3(result.color.a));
    }
    depthAwareMix(colAcc, result, backNearest, fragDepth, depthFactor, mip);
  }
  // Final output
  if (colAcc.a <= 0.001) {
    discard;
  }
  // Single full-volume draws can present an early-terminated ray as opaque.
  // Chunked draws must emit the true per-segment premultiplied alpha so the
  // back-to-front chunk blend reconstructs the full ray without over-occluding
  // deeper chunks.
  // A max projection never early-terminates, so a high alpha means "the
  // brightest sample was nearly opaque", not "the ray saturated". Promoting it
  // to fully opaque would throw away that modulation.
  if (chunkedDraw || mip) {
    FragColor = colAcc;
  } else if (colAcc.a >= localEarlyTermination) {
    FragColor = vec4(colAcc.rgb / colAcc.a, 1.0);
  } else {
    FragColor = colAcc;
  }
  // Cross-fade a streaming chunk in over the coarse floor (premultiplied, so
  // scaling the whole vec4 fades presence + coverage together). 1.0 = no-op.
  FragColor = FragColor * fadeAlpha;
  gl_FragDepth = fragDepth;
}
`,Ci={create(e,t,n,r,i){let a=e.createTexture();return a?(e.bindTexture(e.TEXTURE_3D,a),k(e,e.TEXTURE_3D,e.NEAREST),e.texImage3D(e.TEXTURE_3D,0,e.RGBA8,n,r,i,0,e.RGBA,e.UNSIGNED_BYTE,t),e.bindTexture(e.TEXTURE_3D,null),a):null},write(e,t,n,r,i,a){e.bindTexture(e.TEXTURE_3D,t),e.texSubImage3D(e.TEXTURE_3D,0,0,0,0,r,i,a,e.RGBA,e.UNSIGNED_BYTE,n),e.bindTexture(e.TEXTURE_3D,null)},writeBox(e,t,n){let[r,i,a]=n.origin,[o,s,c]=n.size;e.bindTexture(e.TEXTURE_3D,t),e.texSubImage3D(e.TEXTURE_3D,0,r,i,a,o,s,c,e.RGBA,e.UNSIGNED_BYTE,n.bytes),e.bindTexture(e.TEXTURE_3D,null)},destroy(e,t){e?.deleteTexture(t)}},wi=e=>Si.replace(`#version 300 es
`,`#version 300 es\n${Fe(e)}`);function Ti(e,t){return t.uniforms.clipPlanes=e.getUniformLocation(t.program,`clipPlanes[0]`),t}var Ei=class extends Ze{constructor(e=``){super(Ci,e),this.clipSpaceZeroToOne=!1,this._limitName=`MAX_3D_TEXTURE_SIZE`,this._maxTextureBytes=2**30,this._backendLabel=`WebGL`,this._gl=null,this.shader=null,this._variantShaders=/* @__PURE__ */ new Map,this.depthPickShaderProgram=null,this.drawingLinearSampler=null,this.cubeVAO=null,this.vertexBuffer=null,this.indexBuffer=null}async init(e,t,n){if(!this.isReady){if(this._gl=e,this.max3D=t,this._hasUserBudget=n!==void 0,this._chunkResidencyBytes=n??15e8,this.cubeVAO=e.createVertexArray(),e.bindVertexArray(this.cubeVAO),this.vertexBuffer=e.createBuffer(),e.bindBuffer(e.ARRAY_BUFFER,this.vertexBuffer),e.bufferData(e.ARRAY_BUFFER,new Float32Array(this.cube.vertices),e.STATIC_DRAW),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,3,e.FLOAT,!1,0,0),this.indexBuffer=e.createBuffer(),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,this.indexBuffer),e.bufferData(e.ELEMENT_ARRAY_BUFFER,new Uint16Array(this.cube.indices),e.STATIC_DRAW),e.bindVertexArray(null),this.placeholderOverlay=e.createTexture(),this.placeholderOverlay){e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_WRAP_R,e.CLAMP_TO_EDGE);let t=/* @__PURE__ */ new Uint8Array(32);e.texImage3D(e.TEXTURE_3D,0,e.RGBA,2,2,2,0,e.RGBA,e.UNSIGNED_BYTE,t),e.bindTexture(e.TEXTURE_3D,null)}this._variantShaders=/* @__PURE__ */ new Map,this.shader=Ti(e,new R(e,xi,wi(qe))),this._variantShaders.set(qe,this.shader),this.depthPickShaderProgram=new R(e,Dn,kn),this.depthPickShaderProgram.uniforms.clipPlanes=e.getUniformLocation(this.depthPickShaderProgram.program,`clipPlanes[0]`),this.isReady=!0}}_createFallbackTexture2D(e){let t=e.createTexture();return e.bindTexture(e.TEXTURE_2D,t),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,new Uint8Array([255,255,255,255])),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.bindTexture(e.TEXTURE_2D,null),t}async _loadTexture2D(e,t){let n=await We(t),r=e.createTexture();if(!r)throw Error(`Failed to create texture`);return e.bindTexture(e.TEXTURE_2D,r),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,e.RGBA,e.UNSIGNED_BYTE,n),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.bindTexture(e.TEXTURE_2D,null),r}async _loadTexture2DOrFallback(e,t){return t?this._loadTexture2D(e,t):this._createFallbackTexture2D(e)}_ctx(){return this._gl}_deviceMax3D(e){return e.getParameter(e.MAX_3D_TEXTURE_SIZE)}_deleteTexture(e,t){e.deleteTexture(t)}_orientOneShot(e,t,n,r,i,a,o=null,s=null,c=!1){return fi(e,t,n,r,i,a,o,s,c)}_orientOverlayChunked(e,t,n,r,i,a,o){return pi(e,t,n,r,i,a,o)}_prepareOrientCache(e,t,n,r,i,a,o,s=!1){return ui(e,t,n,r,i,a,o,s)}_destroyOrientCache(e,t){ri(e,t)}_prepareRgbaCache(e,t,n){return zr(e,t,n)}_destroyRgbaCache(e,t){Br(e,t)}_afterVolumeOrient(e){e.bindTexture(e.TEXTURE_3D,null)}_buildGradient(e,t,n){return Fr(e,t,n)}_buildGradientSync(e,t,n){return Fr(e,t,n)}_loadMatcapTex(e,t){return this._loadTexture2DOrFallback(e,t)}_blendOverlays(e,t,n,r,i,a){return wr(e,t,n,r,i,a)??this._createOverlayChunkTexture(e,cr(t.map((t,r)=>{let i=hi(e,t,n);return a?lr(i,a[r]):i}),n,r,i),n)}_createModTex(e,t){return Q(e,t)}_uploadPaqdVolume(e,t,n){let r=e.createTexture();return r?(e.bindTexture(e.TEXTURE_3D,r),e.pixelStorei(e.UNPACK_ALIGNMENT,1),k(e,e.TEXTURE_3D,e.NEAREST),e.texImage3D(e.TEXTURE_3D,0,e.RGBA8,n[0],n[1],n[2],0,e.RGBA,e.UNSIGNED_BYTE,t),e.bindTexture(e.TEXTURE_3D,null),r):null}_uploadPaqdChunk(e,t,n){return Ci.create(e,t,n[0],n[1],n[2])}_uploadPaqdLut(e,t){let n=e.createTexture();return n?(e.bindTexture(e.TEXTURE_2D,n),e.pixelStorei(e.UNPACK_ALIGNMENT,1),k(e,e.TEXTURE_2D,e.NEAREST),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,256,1,0,e.RGBA,e.UNSIGNED_BYTE,t),e.bindTexture(e.TEXTURE_2D,null),n):null}_createChunkedEntry(e){return e}_destroyChunk(e,t){bi(e,[t])}_newChunkUploader(e,t,n,r,i){return yi(e,t,n,()=>this._needsGradient(t),r,i)}_resetChunkBindings(e){}_invalidateBindGroupCache(){}_invalidateBaseChunkBinding(e){}maskOverlayByBackground(e,t){this.overlayTexture&&this.volumeTexture&&(gi(e,this.volumeTexture,this.overlayTexture,[t[0],t[1],t[2]]),this.overlayTexture===this.overlayRgbaCache?.texture&&(this.overlayRgbaCache.key=``))}_createOverlayChunkTexture(e,t,n){let r=e.createTexture();if(!r)throw Error(`_createOverlayChunkTexture: createTexture failed`);return e.bindTexture(e.TEXTURE_3D,r),e.pixelStorei(e.UNPACK_ALIGNMENT,1),k(e,e.TEXTURE_3D,e.LINEAR),e.texImage3D(e.TEXTURE_3D,0,e.RGBA8,n[0],n[1],n[2],0,e.RGBA,e.UNSIGNED_BYTE,t),e.bindTexture(e.TEXTURE_3D,null),r}draw(e,t,n,r,i,a,o,s,c,l,u=!1,d=[0,0,0,0],p=.95,m=1){if(!this.isReady||!this.shader||!this.cubeVAO||!this.indexBuffer||!this.matcapTexture||!this._activeChunked&&!this.volumeTexture)return;let h=this._activeChunked?this.shader:this._variantShader(e,Ce({clipPlanes:l,isClipCutaway:u,renderMode:this.renderMode,cubic:this.isCubicInterpolation&&this._cubicVolumeSafe,gradientAmount:o,gradientOpacity:this.gradientOpacity,silhouette:this.silhouette,hasOverlay:!!this.overlayTexture,hasPaqd:!!this.paqdTexture,hasDrawing:!!this.drawingTexture}))??this.shader,g=this.cube.indices.length;if(h.use(e),h.uniforms.volume&&e.uniform1i(h.uniforms.volume,0),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,this.matcapTexture),h.uniforms.matcap&&e.uniform1i(h.uniforms.matcap,1),h.uniforms.volumeGradient&&e.uniform1i(h.uniforms.volumeGradient,2),e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,this.overlayTexture||this.placeholderOverlay),h.uniforms.overlay&&e.uniform1i(h.uniforms.overlay,3),e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_3D,this.paqdTexture||this.placeholderOverlay),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.NEAREST),h.uniforms.paqd&&e.uniform1i(h.uniforms.paqd,4),e.activeTexture(e.TEXTURE5),e.bindTexture(e.TEXTURE_3D,this.drawingTexture||this.placeholderOverlay),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.NEAREST),h.uniforms.drawing&&e.uniform1i(h.uniforms.drawing,5),!this.drawingLinearSampler){let t=e.createSampler();t&&(e.samplerParameteri(t,e.TEXTURE_MIN_FILTER,e.LINEAR),e.samplerParameteri(t,e.TEXTURE_MAG_FILTER,e.LINEAR),e.samplerParameteri(t,e.TEXTURE_WRAP_S,e.CLAMP_TO_EDGE),e.samplerParameteri(t,e.TEXTURE_WRAP_T,e.CLAMP_TO_EDGE),e.samplerParameteri(t,e.TEXTURE_WRAP_R,e.CLAMP_TO_EDGE),this.drawingLinearSampler=t)}e.activeTexture(e.TEXTURE7),e.bindTexture(e.TEXTURE_3D,this.drawingTexture||this.placeholderOverlay),e.bindSampler(7,this.drawingLinearSampler),h.uniforms.drawingLinear&&e.uniform1i(h.uniforms.drawingLinear,7),e.activeTexture(e.TEXTURE6),this.paqdLutTexture?e.bindTexture(e.TEXTURE_2D,this.paqdLutTexture):e.bindTexture(e.TEXTURE_2D,null),h.uniforms.paqdLut&&e.uniform1i(h.uniforms.paqdLut,6),h.uniforms.mvpMtx&&e.uniformMatrix4fv(h.uniforms.mvpMtx,!1,t),h.uniforms.normMtx&&e.uniformMatrix4fv(h.uniforms.normMtx,!1,n),h.uniforms.matRAS&&e.uniformMatrix4fv(h.uniforms.matRAS,!1,r),h.uniforms.volScale&&e.uniform3fv(h.uniforms.volScale,i);let _=a??[0,0,1];h.uniforms.rayDir&&e.uniform3fv(h.uniforms.rayDir,_.slice(0,3)),h.uniforms.gradientAmount&&e.uniform1f(h.uniforms.gradientAmount,o),h.uniforms.numVolumes&&e.uniform1f(h.uniforms.numVolumes,s),h.uniforms.clipPlanes&&e.uniform4fv(h.uniforms.clipPlanes,l),h.uniforms.clipPlaneColor&&e.uniform4fv(h.uniforms.clipPlaneColor,c),h.uniforms.isClipCutaway&&e.uniform1f(h.uniforms.isClipCutaway,+!!u),h.uniforms.clipPlaneOverlay&&e.uniform1f(h.uniforms.clipPlaneOverlay,+!!this.clipPlaneOverlay),h.uniforms.overlayLayerMode&&e.uniform1f(h.uniforms.overlayLayerMode,0),h.uniforms.renderMode&&e.uniform1f(h.uniforms.renderMode,this.renderMode),h.uniforms.sliceFrac&&e.uniform3fv(h.uniforms.sliceFrac,this.sliceFrac),h.uniforms.isAlphaClipDark&&e.uniform1f(h.uniforms.isAlphaClipDark,+!!this.isAlphaClipDark),h.uniforms.fadeAlpha&&e.uniform1f(h.uniforms.fadeAlpha,1),h.uniforms.paqdUniforms&&e.uniform4fv(h.uniforms.paqdUniforms,d),h.uniforms.earlyTermination&&e.uniform1f(h.uniforms.earlyTermination,p),h.uniforms.backOpacity&&e.uniform1f(h.uniforms.backOpacity,m),e.bindVertexArray(this.cubeVAO),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,this.indexBuffer),e.blendFunc(e.ONE,e.ONE_MINUS_SRC_ALPHA),this._activeChunked?this._drawChunkedVolume(e,h,g,_,r,i,this._activeChunked,!1,m):(e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,this.volumeTexture),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,this.volumeGradientTexture||this.placeholderOverlay),this._setChunkUniforms(e,h,f(this._activeDims)),e.drawElements(e.TRIANGLE_STRIP,g,e.UNSIGNED_SHORT,0)),A(e),e.bindSampler(7,null),e.bindVertexArray(null)}_variantShader(e,t){let n=this._variantShaders.get(t);if(n instanceof R)return n;n||(n=wt(e,xi,wi(t)),this._variantShaders.set(t,n));let r=n.poll();if(r===void 0)return null;let i=r?Ti(e,r):this.shader;return i&&this._variantShaders.set(t,i),i}_setChunkUniforms(e,t,n){t.uniforms.volumeTexDimsFull&&e.uniform3fv(t.uniforms.volumeTexDimsFull,n.volumeDims),t.uniforms.chunkSubOrigin&&e.uniform3fv(t.uniforms.chunkSubOrigin,n.subOrigin),t.uniforms.chunkSubSize&&e.uniform3fv(t.uniforms.chunkSubSize,n.subSize),t.uniforms.dataOriginTexFrac&&e.uniform3fv(t.uniforms.dataOriginTexFrac,n.dataOrigin),t.uniforms.dataSizeTexFrac&&e.uniform3fv(t.uniforms.dataSizeTexFrac,n.dataSize),t.uniforms.rayStepTexVox&&e.uniform3fv(t.uniforms.rayStepTexVox,n.rayStepTexVox),t.uniforms.rayVoxSampleRate&&e.uniform1f(t.uniforms.rayVoxSampleRate,this.sampleRate),t.uniforms.layerGradMode&&e.uniform1f(t.uniforms.layerGradMode,this.layerGradientMode),t.uniforms.gradientOpacity&&e.uniform1f(t.uniforms.gradientOpacity,this.gradientOpacity),t.uniforms.silhouettePower&&e.uniform1f(t.uniforms.silhouettePower,this.silhouette),t.uniforms.overlayOpacityCorrection&&e.uniform1f(t.uniforms.overlayOpacityCorrection,+!!this.isOverlayOpacityCorrected);let r=this.isCubicInterpolation&&this._cubicVolumeSafe&&n.cubicSafe!==!1;t.uniforms.cubicFilter&&e.uniform1f(t.uniforms.cubicFilter,+!!r),t.uniforms.invGamma&&e.uniform1f(t.uniforms.invGamma,ft(this.gamma)*a(n.lodDownsample??1,this.renderMode===de.SLICES?0:this.lodBrightnessCompensation)),t.uniforms.lodOpacityScale&&e.uniform1f(t.uniforms.lodOpacityScale,_e(n.lodDownsample??1,this.lodOpacityCompensation)*Math.max(this.opacityCorrection,1e-6))}_drawChunkedVolume(e,t,n,r,i,a,o,s,l=1){if(!o||o.manager.chunkCount===0)return;e.depthFunc(e.ALWAYS);let d=this.renderMode===de.MAXIMUM;d&&e.blendEquation(e.MAX);let{floorOnly:f,floorActive:p,explode:m,brickOpacity:h,order:g,drawingChunks:_,overlayChunks:v,paqdChunks:y,stackFuse:b,stackRegions:x,stackGen:S,combinedOverlay:C}=this._prepareChunkDraw(o,s,r,a,!1),w=()=>{for(let t of[e.TEXTURE3,e.TEXTURE4,e.TEXTURE5,e.TEXTURE7])e.activeTexture(t),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay)},T=()=>{e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,this.overlayTexture||this.placeholderOverlay),e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_3D,this.paqdTexture||this.placeholderOverlay);let t=this.drawingTexture||this.placeholderOverlay;e.activeTexture(e.TEXTURE5),e.bindTexture(e.TEXTURE_3D,t),e.activeTexture(e.TEXTURE7),e.bindTexture(e.TEXTURE_3D,t)},E=r=>{let a=this.coarseFloorTexture;if(!a)return;let s=r<0;if(e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,a),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,this.coarseFloorGradientTexture??a),!s)w();else{let t=[v||b||C,y,_,_];[e.TEXTURE3,e.TEXTURE4,e.TEXTURE5,e.TEXTURE7].forEach((n,r)=>{t[r]&&(e.activeTexture(n),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay))})}this._setChunkUniforms(e,t,this._floorCubeUniforms(o,r)),t.uniforms.fadeAlpha&&e.uniform1f(t.uniforms.fadeAlpha,h?.[r]??1),t.uniforms.matRAS&&e.uniformMatrix4fv(t.uniforms.matRAS,!1,s?i:xe(o.plan,r,i,m)),e.drawElements(e.TRIANGLE_STRIP,n,e.UNSIGNED_SHORT,0),T()},ee=r=>{e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,r.chunk.volumeTexture),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,r.chunk.volumeGradientTexture),w(),this._setChunkUniforms(e,t,{...c(r.plan,r.index),cubicSafe:o.cubicSafe&&u(r.plan)}),t.uniforms.fadeAlpha&&e.uniform1f(t.uniforms.fadeAlpha,1),t.uniforms.backOpacity&&e.uniform1f(t.uniforms.backOpacity,l),t.uniforms.matRAS&&e.uniformMatrix4fv(t.uniforms.matRAS,!1,xe(r.plan,r.index,i,null)),e.drawElements(e.TRIANGLE_STRIP,n,e.UNSIGNED_SHORT,0),T()};f&&(t.uniforms.backOpacity&&e.uniform1f(t.uniforms.backOpacity,l),E(-1));for(let r of g){if(r.retiring){ee(r.retiring);continue}let a=r.index,s=o.manager.getChunk(a);if(!s){p&&E(a);continue}let u=p?o.manager.fadeFraction(a,this._frameNow,this.chunkFadeMs):1;u<1&&(E(a),this._fadeActive=!0),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,s.volumeTexture),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,s.volumeGradientTexture),b?(e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,b.get(a,x[a],S)??this.placeholderOverlay)):C?(e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,C.manager.getChunk(a)?.volumeTexture??this.placeholderOverlay)):v&&(e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,v[a])),y&&(e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_3D,y[a])),_&&(e.activeTexture(e.TEXTURE5),e.bindTexture(e.TEXTURE_3D,_[a]),e.activeTexture(e.TEXTURE7),e.bindTexture(e.TEXTURE_3D,_[a])),this._setChunkUniforms(e,t,{...c(o.plan,a),cubicSafe:o.cubicSafe}),t.uniforms.fadeAlpha&&e.uniform1f(t.uniforms.fadeAlpha,u*(h?.[a]??1)),t.uniforms.backOpacity&&e.uniform1f(t.uniforms.backOpacity,l),t.uniforms.matRAS&&e.uniformMatrix4fv(t.uniforms.matRAS,!1,xe(o.plan,a,i,m)),e.drawElements(e.TRIANGLE_STRIP,n,e.UNSIGNED_SHORT,0)}d&&e.blendEquation(e.FUNC_ADD),e.depthFunc(e.LESS)}drawOverlayChunked(e,t,n,r,i,a,o,s,c,l,u=!1,d=[0,0,0,0],f=.95){let p=this._activeOverlayChunked;if(!p||!this.isReady||!this.shader||!this.cubeVAO||!this.indexBuffer||!this.matcapTexture||!this.placeholderOverlay)return;let m=this.shader,h=this.cube.indices.length;m.use(e),m.uniforms.volume&&e.uniform1i(m.uniforms.volume,0),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_2D,this.matcapTexture),m.uniforms.matcap&&e.uniform1i(m.uniforms.matcap,1),m.uniforms.volumeGradient&&e.uniform1i(m.uniforms.volumeGradient,2),e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay),m.uniforms.overlay&&e.uniform1i(m.uniforms.overlay,3),e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay),m.uniforms.paqd&&e.uniform1i(m.uniforms.paqd,4),e.activeTexture(e.TEXTURE5),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay),m.uniforms.drawing&&e.uniform1i(m.uniforms.drawing,5),e.activeTexture(e.TEXTURE7),e.bindTexture(e.TEXTURE_3D,this.placeholderOverlay),m.uniforms.drawingLinear&&e.uniform1i(m.uniforms.drawingLinear,7),e.activeTexture(e.TEXTURE6),e.bindTexture(e.TEXTURE_2D,null),m.uniforms.paqdLut&&e.uniform1i(m.uniforms.paqdLut,6),m.uniforms.mvpMtx&&e.uniformMatrix4fv(m.uniforms.mvpMtx,!1,t),m.uniforms.normMtx&&e.uniformMatrix4fv(m.uniforms.normMtx,!1,n),m.uniforms.volScale&&e.uniform3fv(m.uniforms.volScale,i);let g=a??[0,0,1];m.uniforms.rayDir&&e.uniform3fv(m.uniforms.rayDir,g.slice(0,3)),m.uniforms.gradientAmount&&e.uniform1f(m.uniforms.gradientAmount,o),m.uniforms.numVolumes&&e.uniform1f(m.uniforms.numVolumes,s),m.uniforms.clipPlanes&&e.uniform4fv(m.uniforms.clipPlanes,l),m.uniforms.clipPlaneColor&&e.uniform4fv(m.uniforms.clipPlaneColor,c),m.uniforms.isClipCutaway&&e.uniform1f(m.uniforms.isClipCutaway,+!!u),m.uniforms.clipPlaneOverlay&&e.uniform1f(m.uniforms.clipPlaneOverlay,+!!this.clipPlaneOverlay),m.uniforms.overlayLayerMode&&e.uniform1f(m.uniforms.overlayLayerMode,1),m.uniforms.renderMode&&e.uniform1f(m.uniforms.renderMode,this.renderMode),m.uniforms.sliceFrac&&e.uniform3fv(m.uniforms.sliceFrac,this.sliceFrac),m.uniforms.isAlphaClipDark&&e.uniform1f(m.uniforms.isAlphaClipDark,+!!this.isAlphaClipDark),m.uniforms.paqdUniforms&&e.uniform4fv(m.uniforms.paqdUniforms,d),m.uniforms.earlyTermination&&e.uniform1f(m.uniforms.earlyTermination,f),m.uniforms.backOpacity&&e.uniform1f(m.uniforms.backOpacity,1),e.bindVertexArray(this.cubeVAO),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,this.indexBuffer),e.blendFunc(e.ONE,e.ONE_MINUS_SRC_ALPHA),this._drawChunkedVolume(e,m,h,g,r,i,p,!0),A(e),e.bindVertexArray(null)}drawDepthPick(e,t,n,r,i,a,o=!1,s=1,c=[0,0,0,0],l=1){if(!this.isReady||!this.depthPickShaderProgram||!this.cubeVAO||!this.indexBuffer||!this.volumeTexture)return;let u=this.depthPickShaderProgram,d=this.cube.indices.length;u.use(e),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,this.volumeTexture),u.uniforms.volume&&e.uniform1i(u.uniforms.volume,0),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_3D,this.overlayTexture||this.placeholderOverlay),u.uniforms.overlay&&e.uniform1i(u.uniforms.overlay,1),e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,this.paqdTexture||this.placeholderOverlay),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.NEAREST),u.uniforms.paqd&&e.uniform1i(u.uniforms.paqd,2),e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,this.drawingTexture||this.placeholderOverlay),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.NEAREST),u.uniforms.drawing&&e.uniform1i(u.uniforms.drawing,3),u.uniforms.paqdUniforms&&e.uniform4fv(u.uniforms.paqdUniforms,c),u.uniforms.backOpacity&&e.uniform1f(u.uniforms.backOpacity,l),u.uniforms.mvpMtx&&e.uniformMatrix4fv(u.uniforms.mvpMtx,!1,t),u.uniforms.matRAS&&e.uniformMatrix4fv(u.uniforms.matRAS,!1,n),u.uniforms.volScale&&e.uniform3fv(u.uniforms.volScale,r);let p=i??[0,0,1];u.uniforms.rayDir&&e.uniform3fv(u.uniforms.rayDir,p.slice(0,3)),u.uniforms.clipPlanes&&e.uniform4fv(u.uniforms.clipPlanes,a),u.uniforms.isClipCutaway&&e.uniform1f(u.uniforms.isClipCutaway,+!!o),u.uniforms.clipPlaneOverlay&&e.uniform1f(u.uniforms.clipPlaneOverlay,+!!this.clipPlaneOverlay),u.uniforms.numVolumes&&e.uniform1f(u.uniforms.numVolumes,s),u.uniforms.renderMode&&e.uniform1f(u.uniforms.renderMode,this.renderMode),u.uniforms.sliceFrac&&e.uniform3fv(u.uniforms.sliceFrac,this.sliceFrac),u.uniforms.isAlphaClipDark&&e.uniform1f(u.uniforms.isAlphaClipDark,+!!this.isAlphaClipDark),this._setChunkUniforms(e,u,f(this._activeDims)),e.bindVertexArray(this.cubeVAO),e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,this.indexBuffer),e.drawElements(e.TRIANGLE_STRIP,d,e.UNSIGNED_SHORT,0),e.bindVertexArray(null)}destroy(){let e=this._gl;if(e){Cr(e),this.cubeVAO&&e.deleteVertexArray(this.cubeVAO),this.cubeVAO=null,this.vertexBuffer&&e.deleteBuffer(this.vertexBuffer),this.indexBuffer&&e.deleteBuffer(this.indexBuffer),this.vertexBuffer=null,this.indexBuffer=null,this._destroyBaseResources(e),this.drawingLinearSampler&&e.deleteSampler(this.drawingLinearSampler),this.drawingLinearSampler=null;for(let t of new Set([...this._variantShaders.values()].map(e=>e.program)))e.deleteProgram(t);this._variantShaders.clear(),this.shader=null,_i(e),Ir(e),this.isReady=!1,this._gl=null}}},Di=`#version 300 es
layout(location=0) in vec3 pos;
uniform int axCorSag;
uniform mat4 mvpMtx;
uniform mat4 frac2mm;
uniform float slice;
uniform vec3 chunkSubOrigin;
uniform vec3 chunkSubSize;
out vec3 texPos;

void main(void) {
  // pos.xy are in 0-1 range; map them into this chunk's in-plane data
  // sub-region of the full-volume [0,1] cube. The depth axis stays at
  // 'slice'. Non-chunked volumes pass chunkSubOrigin 0 / chunkSubSize 1,
  // reducing this to the identity mapping.
  if (axCorSag > 1) {
    // Sagittal: depth = X, in-plane = (Y, Z)
    texPos = vec3(
      slice,
      chunkSubOrigin.y + pos.x * chunkSubSize.y,
      chunkSubOrigin.z + pos.y * chunkSubSize.z);
  } else if (axCorSag > 0) {
    // Coronal: depth = Y, in-plane = (X, Z)
    texPos = vec3(
      chunkSubOrigin.x + pos.x * chunkSubSize.x,
      slice,
      chunkSubOrigin.z + pos.y * chunkSubSize.z);
  } else {
    // Axial: depth = Z, in-plane = (X, Y)
    texPos = vec3(
      chunkSubOrigin.x + pos.x * chunkSubSize.x,
      chunkSubOrigin.y + pos.y * chunkSubSize.y,
      slice);
  }

  // Transform from fractional to mm space, then apply MVP
  vec4 mm = frac2mm * vec4(texPos, 1.0);
  gl_Position = mvpMtx * mm;
}
`,Oi=`#version 300 es
precision highp int;
precision highp float;

uniform highp sampler3D volume;
uniform highp sampler3D overlay;
uniform float opacity;
uniform float overlayAlphaShader;
uniform float overlayOpacity;  // opacity of overlay volume (0-1)
uniform int isAlphaClipDark;
uniform int isChannelStack;  // >0 = fused channels draw on opaque black
uniform int isColormapAlphaOn2D;  // >0 = background's baked colormap alpha scales slice opacity
uniform float numVolumes;  // number of loaded volumes (1 = no overlay, 2+ = has overlay)
uniform highp sampler3D drawing;
uniform float drawRimOpacity;
uniform float drawRimWidth;
uniform float numPaqd;
uniform vec4 paqdUniforms;
uniform highp sampler3D paqd;
uniform highp sampler2D paqdLut;
uniform int axCorSag;
uniform int isV1SliceShader;
uniform float overlayOutlineWidth;
// Chunked-volume sampling transform. Identity for non-chunked volumes
// (chunkSubOrigin 0, chunkSubSize 1, chunkDataOrigin 0, chunkDataSize 1).
uniform vec3 chunkSubOrigin;
uniform vec3 chunkSubSize;
uniform vec3 chunkDataOrigin;
uniform vec3 chunkDataSize;
// Full volume voxel dims — texture-size-independent (the bound volume
// texture may be a single chunk smaller than the whole volume).
uniform vec3 volumeTexDimsFull;
// Streaming cross-fade weight [0,1]; 1 = fully present (floor / settled chunk).
uniform float fadeAlpha;
// Display-gamma exponent for intensity-derived colour: the reciprocal of
// scene.gamma, times this chunk's per-level brightness compensation.
// 1 = exact no-op.
uniform float invGamma;

in vec3 texPos;
out vec4 color;
${wn}
// Overlay alpha of the voxel holding pos. The outline classifies whole voxels:
// interpolated alpha reaches 1.0 only between supra-threshold voxel centres,
// which is a zero-width line for a cluster one voxel wide.
float overlayVoxelAlpha(vec3 pos) {
  ivec3 dims = textureSize(overlay, 0);
  return texelFetch(overlay, clamp(ivec3(pos * vec3(dims)), ivec3(0), dims - 1), 0).a;
}
${Cn}
void main() {
  // Past the volume edge (mosaic tile): draw nothing, not the clamped edge slice.
  vec3 vox = texPos * volumeTexDimsFull;
  if (any(lessThan(vox, vec3(-0.01))) || any(greaterThan(vox, volumeTexDimsFull + 0.01)))
    discard;
  // Map the full-volume texPos into this chunk's local texture (skips the
  // halo). Identity for non-chunked volumes.
  vec3 volPos =
    (texPos - chunkSubOrigin) / chunkSubSize * chunkDataSize + chunkDataOrigin;
  // Sample background volume
  vec4 background = texture(volume, volPos);
  color = vec4(applyGamma(background.rgb, invGamma), opacity);

  // Opt-in: scale by the colormap alpha the orient prepass baked, so a
  // palette that carries its structure in alpha reads the same in 2D as it
  // does in the 3D ray-march (which always samples this alpha). Off by
  // default, since most colormaps ramp alpha and would gain a 2D fade.
  if (isColormapAlphaOn2D != 0) {
    color.a *= background.a;
  }

  // Handle alpha clipping for dark values (FSLeyes style)
  if ((isAlphaClipDark != 0) && (background.a == 0.0)) {
    color.a = 0.0;
  }

  // Apply overlay alpha modulation
  color.a *= overlayAlphaShader;

  // A channel stack draws opaque, on black, as fluorescence viewers do: its
  // volumes[0] is one of the channels fused into the overlay texture, so the
  // canvas background must not show through.
  if (isChannelStack != 0) {
    color = vec4(0.0, 0.0, 0.0, 1.0);
  }

  // Overlay blending (only when overlay volumes are loaded)
  if (numVolumes > 1.0) {
    {
      vec4 ocolor = texture(overlay, volPos);
      ocolor.a *= overlayOpacity;
      // V1 fiber line visualization: render colored line along fiber direction within each voxel
      if ((isV1SliceShader != 0) && (ocolor.a > 0.0)) {
        uint alpha = uint(ocolor.a * 255.0);
        vec3 xyzFlip = vec3(float((uint(1) & alpha) > uint(0)), float((uint(2) & alpha) > uint(0)), float((uint(4) & alpha) > uint(0)));
        xyzFlip = (xyzFlip * 2.0) - 1.0;
        vec3 v1 = ocolor.rgb;
        v1 = normalize(v1 * xyzFlip);
        vec3 vxl = fract(vox) - 0.5;
        vxl.x = -vxl.x;
        float t = dot(vxl, v1);
        vec3 P = t * v1;
        float dx = length(P - vxl);
        ocolor.a = 1.0 - smoothstep(0.2, 0.25, dx);
        ocolor.a *= length(ocolor.rgb);
        ocolor.rgb = normalize(ocolor.rgb);
        float pan = 0.5;
        if (axCorSag == 0) vxl.z -= pan;
        if (axCorSag == 1) vxl.y -= pan;
        if (axCorSag == 2) vxl.x += pan;
        t = dot(vxl, v1);
        P = t * v1;
        float dx2 = length(P - vxl);
        ocolor.rgb += (dx2 - dx - 0.5 * pan);
      } else {
        // Gamma the colormapped overlay like the background. Skipped in the V1
        // branch above, where rgb is a normalized fiber DIRECTION, not a
        // colour — a pow() there would bend the encoded vector.
        ocolor.rgb = applyGamma(ocolor.rgb, invGamma);
      }
      // Overlay outline: a black border just outside the supra-threshold
      // voxels, so the outline never covers them
      if (overlayOutlineWidth > 0.0) {
        vec3 vx = overlayOutlineWidth / vec3(textureSize(overlay, 0));
        vec3 vxR = vec3(volPos.x+vx.x, volPos.y, volPos.z);
        vec3 vxL = vec3(volPos.x-vx.x, volPos.y, volPos.z);
        vec3 vxA = vec3(volPos.x, volPos.y+vx.y, volPos.z);
        vec3 vxP = vec3(volPos.x, volPos.y-vx.y, volPos.z);
        vec3 vxS = vec3(volPos.x, volPos.y, volPos.z+vx.z);
        vec3 vxI = vec3(volPos.x, volPos.y, volPos.z-vx.z);
        if (overlayVoxelAlpha(volPos) < 1.0) {
          // Sub-threshold voxel: check if any in-plane neighbor is supra-threshold
          float na = 0.0;
          if (axCorSag != 2) { na = max(na, overlayVoxelAlpha(vxR)); na = max(na, overlayVoxelAlpha(vxL)); }
          if (axCorSag != 1) { na = max(na, overlayVoxelAlpha(vxA)); na = max(na, overlayVoxelAlpha(vxP)); }
          if (axCorSag != 0) { na = max(na, overlayVoxelAlpha(vxS)); na = max(na, overlayVoxelAlpha(vxI)); }
          // In-plane diagonal corners
          if (axCorSag == 0) { na = max(na, overlayVoxelAlpha(vec3(volPos.x+vx.x, volPos.y+vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x-vx.x, volPos.y+vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x+vx.x, volPos.y-vx.y, volPos.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x-vx.x, volPos.y-vx.y, volPos.z))); }
          if (axCorSag == 1) { na = max(na, overlayVoxelAlpha(vec3(volPos.x+vx.x, volPos.y, volPos.z+vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x-vx.x, volPos.y, volPos.z+vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x+vx.x, volPos.y, volPos.z-vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x-vx.x, volPos.y, volPos.z-vx.z))); }
          if (axCorSag == 2) { na = max(na, overlayVoxelAlpha(vec3(volPos.x, volPos.y+vx.y, volPos.z+vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x, volPos.y-vx.y, volPos.z+vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x, volPos.y+vx.y, volPos.z-vx.z))); na = max(na, overlayVoxelAlpha(vec3(volPos.x, volPos.y-vx.y, volPos.z-vx.z))); }
          if (na >= 1.0) { ocolor = vec4(0.0, 0.0, 0.0, 1.0); }
        }
      }
      float a = color.a + ocolor.a * (1.0 - color.a);
      if (a > 0.0) {
        color.rgb = mix(color.rgb, ocolor.rgb, ocolor.a / a);
        color.a = a;
      }
    }
  }

  // PAQD blending (raw data with GPU-side LUT lookup + easing)
  // Label indices use nearest-neighbor (texelFetch); probabilities use linear
  // interpolation (texture()) for smooth distance-field boundaries.
  if (numPaqd > 0.0) {
    ivec3 pDims = textureSize(paqd, 0);
    if (pDims.x > 2) {
      // Nearest: label indices (R,G) — interpolating discrete indices is meaningless.
      // Sampled through volPos so a chunked PAQD layer reads its per-chunk
      // texture (volPos is the identity transform for non-chunked volumes).
      ivec3 pCoord = clamp(ivec3(volPos * vec3(pDims)), ivec3(0), pDims - 1);
      vec4 raw = texelFetch(paqd, pCoord, 0);
      // Linear: probabilities (B,A) — smooth distance-field-like alpha
      vec4 smoothProb = texture(paqd, volPos);
      float prob1 = smoothProb.b;
      float prob2 = smoothProb.a;
      float total = prob1 + prob2;
      if (total > 0.004) {
        int idx1 = int(round(raw.r * 255.0));
        int idx2 = int(round(raw.g * 255.0));
        vec4 c1 = texelFetch(paqdLut, ivec2(clamp(idx1, 0, 255), 0), 0);
        vec4 c2 = texelFetch(paqdLut, ivec2(clamp(idx2, 0, 255), 0), 0);
        float w = prob2 / total;
        vec3 prgb = mix(c1.rgb, c2.rgb, w);
        float palpha = paqdEaseAlpha(prob1, paqdUniforms);
        if (palpha > 0.0) {
          // Always blend PAQD in front for 2D slices (background is typically opaque)
          float a = palpha + color.a * (1.0 - palpha);
          color = vec4(mix(color.rgb, prgb, palpha / max(a, 0.001)), a);
        }
      }
    }
  }

  // Discard fully transparent pixels so they don't write to the depth buffer
  // (allows meshes behind transparent slice areas to show through)
  if (color.a <= 0.0) {
    discard;
  }

  // Drawing overlay (nearest-neighbor via texelFetch) — always runs.
  // Sampled through volPos so a chunked drawing layer reads its per-chunk
  // texture (volPos is the identity transform for non-chunked volumes).
  ivec3 drawDims = textureSize(drawing, 0);
  ivec3 drawCoord = clamp(ivec3(volPos * vec3(drawDims)), ivec3(0), drawDims - 1);
  vec4 drawColor = texelFetch(drawing, drawCoord, 0);
  if (drawColor.a > 0.0) {
    float da = drawColor.a;
    if (drawRimOpacity >= 0.0) {
      // One probe drawRimWidth pixels out: a region thinner than that may get no rim.
      vec3 offsetX = dFdx(volPos) * drawRimWidth;
      vec3 offsetY = dFdy(volPos) * drawRimWidth;
      vec3 L = texture(drawing, volPos - offsetX).rgb;
      vec3 R = texture(drawing, volPos + offsetX).rgb;
      vec3 T = texture(drawing, volPos - offsetY).rgb;
      vec3 B = texture(drawing, volPos + offsetY).rgb;
      vec3 drawV = drawColor.rgb;
      if (any(notEqual(L, drawV)) || any(notEqual(R, drawV)) ||
          any(notEqual(T, drawV)) || any(notEqual(B, drawV)))
        da = drawRimOpacity;
    }
    color.rgb = mix(color.rgb, drawColor.rgb, da);
    color.a = max(color.a, drawColor.a);
  }
  // Cross-fade a streaming fine chunk in over the coarse floor: scale only the
  // alpha (straight-alpha blend), so the floor behind shows through until the
  // chunk has fully faded in. 1.0 = no-op (floor draws + settled chunks).
  color.a *= fadeAlpha;
}
`,ki=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._vao=null,this._vertexBuffer=null,this._placeholderOverlay=null,this._drawingStore=null,this._placeholderDrawing=null,this._placeholderPaqd=null,this._placeholderLut2D=null,this._samplerLinear=null,this._samplerNearest=null,this.gamma=oe.gamma,this.lodBrightnessCompensation=S.lodBrightnessCompensation}init(e){if(this.isReady)return;this._gl=e,this._shader=new R(e,Di,Oi),this._samplerLinear=Ai(e,e.LINEAR),this._samplerNearest=Ai(e,e.NEAREST);let t=yt(e);if(this._vao=t.vao,this._vertexBuffer=t.vbo,this._placeholderOverlay=ji(e,e.LINEAR),!this._placeholderOverlay)throw Error(`Failed to create slice placeholder texture`);this._placeholderDrawing=ji(e,e.NEAREST),this._placeholderPaqd=ji(e,e.NEAREST),this._placeholderLut2D=e.createTexture(),this._placeholderLut2D&&(e.bindTexture(e.TEXTURE_2D,this._placeholderLut2D),k(e,e.TEXTURE_2D,e.NEAREST),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,/* @__PURE__ */ new Uint8Array(4)),e.bindTexture(e.TEXTURE_2D,null)),this.isReady=!0}getPlaceholderOverlay(){return this._placeholderOverlay}draw(e,t,n,r,i,o,s,c,l=1,u={background:!1,overlay:!1},d=1,p=null,m=null,h=0,g=[0,0,0,0],_=!1,v,y=-1,b=!1,x=1){if(!this.isReady||!t||!this._shader||!this._vao||!r.frac2mm)return;let S=v??f(r.dimsRAS?[r.dimsRAS[1],r.dimsRAS[2],r.dimsRAS[3]]:[1,1,1]);this._shader.use(e);let C=e=>e?this._samplerNearest:this._samplerLinear;e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_3D,t),e.bindSampler(0,C(u.background)),e.uniform1i(this._shader.uniforms.volume,0),e.activeTexture(e.TEXTURE1),e.bindTexture(e.TEXTURE_3D,n||this._placeholderOverlay),e.bindSampler(1,C(u.overlay)),e.uniform1i(this._shader.uniforms.overlay,1);let w=this._drawingStore?.chunks??null,T=y>=0&&w?w[y]:this._drawingStore?.texture??null;e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_3D,T||this._placeholderDrawing),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.NEAREST),this._shader.uniforms.drawing&&e.uniform1i(this._shader.uniforms.drawing,2),e.activeTexture(e.TEXTURE3),e.bindTexture(e.TEXTURE_3D,p||this._placeholderPaqd),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MIN_FILTER,e.LINEAR),e.texParameteri(e.TEXTURE_3D,e.TEXTURE_MAG_FILTER,e.LINEAR),this._shader.uniforms.paqd&&e.uniform1i(this._shader.uniforms.paqd,3),e.activeTexture(e.TEXTURE4),e.bindTexture(e.TEXTURE_2D,m||this._placeholderLut2D),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MIN_FILTER,e.NEAREST),e.texParameteri(e.TEXTURE_2D,e.TEXTURE_MAG_FILTER,e.NEAREST),this._shader.uniforms.paqdLut&&e.uniform1i(this._shader.uniforms.paqdLut,4),this._shader.uniforms.axCorSag&&e.uniform1i(this._shader.uniforms.axCorSag,s),this._shader.uniforms.slice&&e.uniform1f(this._shader.uniforms.slice,c),this._shader.uniforms.opacity&&e.uniform1f(this._shader.uniforms.opacity,i.isChannelStack?0:tt(r)),this._shader.uniforms.overlayAlphaShader&&e.uniform1f(this._shader.uniforms.overlayAlphaShader,i.overlayAlphaShader??1),this._shader.uniforms.overlayOpacity&&e.uniform1f(this._shader.uniforms.overlayOpacity,d),this._shader.uniforms.isAlphaClipDark&&e.uniform1i(this._shader.uniforms.isAlphaClipDark,+!!i.isAlphaClipDark),this._shader.uniforms.isChannelStack&&e.uniform1i(this._shader.uniforms.isChannelStack,+!!i.isChannelStack),this._shader.uniforms.isColormapAlphaOn2D&&e.uniform1i(this._shader.uniforms.isColormapAlphaOn2D,+!!i.isColormapAlphaOn2D),this._shader.uniforms.numVolumes&&e.uniform1f(this._shader.uniforms.numVolumes,l),this._shader.uniforms.drawRimOpacity&&e.uniform1f(this._shader.uniforms.drawRimOpacity,i.drawRimOpacity??-1),this._shader.uniforms.drawRimWidth&&e.uniform1f(this._shader.uniforms.drawRimWidth,i.drawRimWidth??1),this._shader.uniforms.numPaqd&&e.uniform1f(this._shader.uniforms.numPaqd,h),this._shader.uniforms.paqdUniforms&&e.uniform4f(this._shader.uniforms.paqdUniforms,g[0],g[1],g[2],g[3]),this._shader.uniforms.isV1SliceShader&&e.uniform1i(this._shader.uniforms.isV1SliceShader,+!!_),this._shader.uniforms.overlayOutlineWidth&&e.uniform1f(this._shader.uniforms.overlayOutlineWidth,i.overlayOutlineWidth??0),this._shader.uniforms.chunkSubOrigin&&e.uniform3fv(this._shader.uniforms.chunkSubOrigin,S.subOrigin),this._shader.uniforms.chunkSubSize&&e.uniform3fv(this._shader.uniforms.chunkSubSize,S.subSize),this._shader.uniforms.chunkDataOrigin&&e.uniform3fv(this._shader.uniforms.chunkDataOrigin,S.dataOrigin),this._shader.uniforms.chunkDataSize&&e.uniform3fv(this._shader.uniforms.chunkDataSize,S.dataSize),this._shader.uniforms.volumeTexDimsFull&&e.uniform3fv(this._shader.uniforms.volumeTexDimsFull,S.volumeDims),this._shader.uniforms.fadeAlpha&&e.uniform1f(this._shader.uniforms.fadeAlpha,x),this._shader.uniforms.invGamma&&e.uniform1f(this._shader.uniforms.invGamma,ft(this.gamma)*a(S.lodDownsample,this.lodBrightnessCompensation)),this._shader.uniforms.frac2mm&&e.uniformMatrix4fv(this._shader.uniforms.frac2mm,!1,r.frac2mm),this._shader.uniforms.mvpMtx&&e.uniformMatrix4fv(this._shader.uniforms.mvpMtx,!1,o),e.enable(e.BLEND),A(e),e.depthMask(!b),e.disable(e.CULL_FACE),e.bindVertexArray(this._vao),e.drawArrays(e.TRIANGLE_STRIP,0,4),e.bindVertexArray(null),e.enable(e.CULL_FACE),e.bindSampler(0,null),e.bindSampler(1,null)}setDrawingStore(e){this._drawingStore=e}destroy(){let e=this._gl;e&&(j(e,this._shader,this._vao,this._vertexBuffer),this._placeholderOverlay&&e.deleteTexture(this._placeholderOverlay),this._placeholderDrawing&&e.deleteTexture(this._placeholderDrawing),this._placeholderPaqd&&e.deleteTexture(this._placeholderPaqd),this._placeholderLut2D&&e.deleteTexture(this._placeholderLut2D),this._drawingStore=null,e.deleteSampler(this._samplerLinear),e.deleteSampler(this._samplerNearest),this._vao=null,this._vertexBuffer=null,this._placeholderOverlay=null,this._placeholderDrawing=null,this._placeholderPaqd=null,this._placeholderLut2D=null,this._shader=null,this._samplerLinear=null,this._samplerNearest=null,this.isReady=!1,this._gl=null)}};function Ai(e,t){let n=e.createSampler();if(!n)return null;e.samplerParameteri(n,e.TEXTURE_MIN_FILTER,t),e.samplerParameteri(n,e.TEXTURE_MAG_FILTER,t);for(let t of[e.TEXTURE_WRAP_S,e.TEXTURE_WRAP_T,e.TEXTURE_WRAP_R])e.samplerParameteri(n,t,e.CLAMP_TO_EDGE);return n}function ji(e,t){let n=e.createTexture();return n?(e.bindTexture(e.TEXTURE_3D,n),k(e,e.TEXTURE_3D,t),e.texImage3D(e.TEXTURE_3D,0,e.RGBA,2,2,2,0,e.RGBA,e.UNSIGNED_BYTE,/* @__PURE__ */ new Uint8Array(32)),e.bindTexture(e.TEXTURE_3D,null),n):null}var Mi=`#version 300 es
layout(location=0) in vec3 aPos;
layout(location=1) in vec2 aUV;
uniform mat4 mvpMtx;
out vec2 vUV;
void main(){ vUV = aUV; gl_Position = mvpMtx * vec4(aPos, 1.0); }`,Ni=(e,t=!1)=>`#version 300 es
precision highp float;
in vec2 vUV;
uniform sampler2D tileTex;
uniform int isNearest;
${ve}
${m(e)}
${b(t)}
out vec4 outColor;
void main(){
  vec2 uv = vUV;
  ivec2 iSize = textureSize(tileTex, 0);
  // Nearest: clamp to the interior's edge texels so the gutter never shows
  // (as the 2D slide shader does).
  if (isNearest == 1) {
    vec2 size = vec2(iSize);
    uv = clamp(uv * size, vec2(1.5), size - 1.5) / size;
  }
  vec4 c = texture(tileTex, uv);
  c.rgb = blendLabel(c.rgb, vUV * vec2(iSize), iSize);
  outColor = vec4(applyColorLut(applyRgbWindow(c.rgb)), c.a);
}`;function Pi(e,t,n){let r=new R(e,Mi,Ni(t,n));return r.use(e),e.uniform1i(r.uniforms.tileTex??null,0),e.uniform1i(r.uniforms.colorLut??null,1),e.uniform1i(r.uniforms.labelTexture??null,2),r}function Fi(e){let t=e.createVertexArray(),n=e.createBuffer();if(!t||!n)throw Error(`Failed to create slide-plane GL objects`);return e.bindVertexArray(t),e.bindBuffer(e.ARRAY_BUFFER,n),e.enableVertexAttribArray(0),e.vertexAttribPointer(0,3,e.FLOAT,!1,20,0),e.enableVertexAttribArray(1),e.vertexAttribPointer(1,2,e.FLOAT,!1,20,12),e.bindVertexArray(null),[t,n]}var Ii=class extends Re{constructor(){super(new Mt,new jt,e=>{this._gl?.deleteTexture(e.texture),e.labels&&this._gl?.deleteTexture(e.labels)}),this._gl=null,this._shader=null,this._lutShader=null,this._windowShaders=[null,null],this._vao=null,this._vbo=null,this._annVao=null,this._annVbo=null,this._nearestSampler=null,this._built=[],this._builtFor=null,this._insets=[],this._drawn=[],this._bgTex=null,this._bgSource=/* @__PURE__ */ new Float64Array(4),this._annTex=null,this._luts=new St}init(e){if(!this.isReady){this._gl=e,this._gutter.gl=e,this._fuser.gl=e,this._shader=Pi(e,!1,!1),this._lutShader=Pi(e,!0,!1),[this._vao,this._vbo]=Fi(e),[this._annVao,this._annVbo]=Fi(e),this._nearestSampler=e.createSampler();for(let t of[e.TEXTURE_MIN_FILTER,e.TEXTURE_MAG_FILTER])e.samplerParameteri(this._nearestSampler,t,e.NEAREST);for(let t of[e.TEXTURE_WRAP_S,e.TEXTURE_WRAP_T])e.samplerParameteri(this._nearestSampler,t,e.CLAMP_TO_EDGE);this.isReady=!0}}_begin(e,t,n){t.use(e),t.uniforms.mvpMtx&&e.uniformMatrix4fv(t.uniforms.mvpMtx,!1,n),e.uniform1i(t.uniforms.isNearest??null,0),e.uniform1i(t.uniforms.labelBlend??null,0),e.enable(e.DEPTH_TEST),e.depthMask(!1),e.disable(e.CULL_FACE),e.enable(e.BLEND),A(e)}_buildVertices(e,t,n,r){e.bufferData(e.ARRAY_BUFFER,Ne(t,n,r,this._insets),e.STATIC_DRAW),this._built=t,this._builtFor={slide:n,pixelToWorld:r}}draw(e,n,i,a,o){if(!this.isReady||!this._shader||!this._vao||!this._vbo)return;let s=this._gatherTiles(a,i);this._beginTextureFrame(s);let c=this._cached,l=this._ats;e.activeTexture(e.TEXTURE0);let u=this._drawn;le(this._textures,l,c,e=>Je(this._fuser,this._gutter,this._textures,l[e],a,c[e],!0,!1),u),this._fuser.flush(this._gutter,this._textures,!0),e.bindVertexArray(this._vao),e.bindBuffer(e.ARRAY_BUFFER,this._vbo);let d=o&&a.manifest.backgroundColor,f=this._builtFor;nt(i,this._built)&&f?.slide===a&&f.pixelToWorld===o||this._buildVertices(e,i,a,o),d&&(this._begin(e,this._shader,n),e.bindTexture(e.TEXTURE_2D,this._absentTexture(e,a)),e.drawArrays(e.TRIANGLE_STRIP,0,4));let p=a.displayColorLut,m=a.rgbWindow,h=p&&this._lutShader||this._shader;if(m){let t=+!!p;h=this._windowShaders[t]??=Pi(e,!!p,!0)}p&&this._luts.bind(e,p),this._begin(e,h,n);let g=null,_=!1,v=0,y,b=a.channelBlend===`additive`?2:1;for(let n=0;n<i.length;n++){let a=u[n];if(!a)continue;let o=this._insets[n];if(a.width!==o.width||a.height!==o.height){this._insets[n]=a;let r=i[n];e.bufferSubData(e.ARRAY_BUFFER,(n+1)*20*4,t(r,a))}let s=this.isNearestInterpolation||a.nearest===!0;if(s!==_&&(_=s,e.uniform1i(h.uniforms.isNearest??null,+!!s),e.bindSampler(0,s?this._nearestSampler:null)),m){let t=a.fused===void 0?m:r;t!==g&&(g=t,e.uniform4fv(h.uniforms.rgbScale??null,t,0,4),e.uniform4fv(h.uniforms.rgbOffset??null,t,4,4))}let c=a.labels?b:0;c!==v&&(v=c,e.uniform1i(h.uniforms.labelBlend??null,c)),a.labels&&(e.activeTexture(e.TEXTURE2),y===void 0&&(y=e.getParameter(e.TEXTURE_BINDING_2D)),e.bindTexture(e.TEXTURE_2D,a.labels),e.activeTexture(e.TEXTURE0)),e.bindTexture(e.TEXTURE_2D,a.texture),e.drawArrays(e.TRIANGLE_STRIP,(n+1)*4,4)}y!==void 0&&(e.activeTexture(e.TEXTURE2),e.bindTexture(e.TEXTURE_2D,y),e.activeTexture(e.TEXTURE0)),e.bindSampler(0,null),p&&this._luts.bind(e,null),e.bindVertexArray(null),e.depthMask(!0)}_absentTexture(e,t){return Te(t.backgroundColor,this._bgSource,this._bgColor,this._bgTex!==null)&&(this._bgTex??=e.createTexture(),e.bindTexture(e.TEXTURE_2D,this._bgTex),e.pixelStorei(e.UNPACK_FLIP_Y_WEBGL,!1),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,1,1,0,e.RGBA,e.UNSIGNED_BYTE,this._bgColor),k(e,e.TEXTURE_2D,e.NEAREST)),this._bgTex}drawAnnotation(e,t,n){this.isReady&&this._shader&&this._annVao&&(this._annTex||=e.createTexture(),this._annTex&&(e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,this._annTex),this._annVersion!==n.version&&(e.pixelStorei(e.UNPACK_FLIP_Y_WEBGL,!1),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,n.width,n.height,0,e.RGBA,e.UNSIGNED_BYTE,n.rgba),k(e,e.TEXTURE_2D,e.LINEAR,e.NEAREST),this._annVersion=n.version),this._begin(e,this._shader,t),e.bindVertexArray(this._annVao),this._annCorners!==n.corners&&(e.bindBuffer(e.ARRAY_BUFFER,this._annVbo),e.bufferData(e.ARRAY_BUFFER,re(n.corners),e.STATIC_DRAW),this._annCorners=n.corners),e.drawArrays(e.TRIANGLE_STRIP,0,4),e.bindVertexArray(null),e.depthMask(!0)))}destroy(){this._budget.clear();let e=this._gl;if(e){this._destroyBase(),this._luts.clear(e);for(let t of[this._annTex,this._bgTex])t&&e.deleteTexture(t);for(let t of[this._vao,this._annVao])t&&e.deleteVertexArray(t);for(let t of[this._vbo,this._annVbo])t&&e.deleteBuffer(t);e.deleteSampler(this._nearestSampler),this._shader?.program&&e.deleteProgram(this._shader.program);for(let t of[this._lutShader,...this._windowShaders])t&&e.deleteProgram(t.program);this._lutShader=null,this._windowShaders.fill(null),this._shader=null,this._vao=this._annVao=null,this._vbo=this._annVbo=null,this._annTex=this._bgTex=null,this._nearestSampler=null,this._built=[],this._builtFor=null,this._gl=null}}},Li=`#version 300 es
precision highp float;

uniform vec2 canvasSize;
uniform vec2 texSize;

out vec2 vUv;

void main() {
    int vIdx = gl_VertexID;
    vec2 pos = vec2(0.0);
    if (vIdx == 1) { pos.x = 1.0; }
    else if (vIdx == 2) { pos.y = 1.0; }
    else if (vIdx == 3) { pos.x = 1.0; pos.y = 1.0; }

    // Aspect-ratio-correct "contain" fit
    float canvasAspect = canvasSize.x / canvasSize.y;
    float texAspect = texSize.x / texSize.y;
    vec2 scale = vec2(1.0);
    if (texAspect > canvasAspect) {
        scale.y = canvasAspect / texAspect;
    } else {
        scale.x = texAspect / canvasAspect;
    }
    vec2 offset = (vec2(1.0) - scale) * 0.5;
    vec2 ndc = (offset + pos * scale) * 2.0 - 1.0;

    gl_Position = vec4(ndc.x, -ndc.y, 0.0, 1.0);
    vUv = pos;
}
`,Ri=`#version 300 es
precision highp float;

uniform sampler2D thumbTex;

in vec2 vUv;
out vec4 fragColor;

void main() {
    fragColor = texture(thumbTex, vUv);
}
`,zi=class extends E{constructor(...e){super(...e),this._gl=null,this._shader=null,this._texture=null,this._texWidth=0,this._texHeight=0,this._canvasWidth=1,this._canvasHeight=1}init(e){this.isReady||=(this._gl=e,this._shader=new R(e,Li,Ri),!0)}async loadThumbnail(e,t){if(!this.isReady)return;this._texture&&=(e.deleteTexture(this._texture),null);let n=await We(t);this._texWidth=n.width,this._texHeight=n.height,this._texture=e.createTexture(),this._texture&&(e.bindTexture(e.TEXTURE_2D,this._texture),k(e,e.TEXTURE_2D,e.LINEAR),e.texImage2D(e.TEXTURE_2D,0,e.RGBA,e.RGBA,e.UNSIGNED_BYTE,n))}resize(e,t,n){this._canvasWidth=t,this._canvasHeight=n}draw(e){if(!this.isReady||!this._shader||!this._texture)return;let{uniforms:t}=this._shader;this._shader.use(e),e.uniform2f(t.canvasSize,this._canvasWidth,this._canvasHeight),e.uniform2f(t.texSize,this._texWidth,this._texHeight),e.depthMask(!1),e.disable(e.DEPTH_TEST),e.disable(e.CULL_FACE),e.enable(e.BLEND),A(e),e.activeTexture(e.TEXTURE0),e.bindTexture(e.TEXTURE_2D,this._texture),e.uniform1i(t.thumbTex,0),e.drawArrays(e.TRIANGLE_STRIP,0,4),e.depthMask(!0),e.enable(e.DEPTH_TEST),e.enable(e.CULL_FACE)}hasTexture(){return this._texture!==null}destroy(){let e=this._gl;e&&(this._texture&&=(e.deleteTexture(this._texture),null),this._shader?.program&&e.deleteProgram(this._shader.program),this._shader=null,this.isReady=!1,this._gl=null)}},$=/* @__PURE__ */ new WeakMap,Bi=class extends Ge{constructor(e,t,n={}){super(e,t,n,`NVGlview`),this._backendName=`WebGL2`,this._isWebGPU=!1,this._cinematicUnavailableMsg=`cinematic unavailable (no EXT_color_buffer_float, or its shaders failed); drawing COMPOSITE`,this.gl=null,this._contextLost=!1,this.cinematicRenderer=new Yt,this.max2D=0,this.max3D=0,this.fontTexture=null,this.crosshairRenderer=new tr,this.lineRenderer=new _t,this.boxLineRenderer=new Lt,this.compassRenderer=new $n,this.polygonRenderer=new ir,this.polygon3DRenderer=new sr,this.fontRenderer=new Ct,this.colorbarRenderer=new Qt,this.thumbnailRenderer=new zi,this.sliceRenderer=new ki,this.slidePlaneRenderer=new Ii,this.orientCubeGpu=null,this._bench=null,this._handleContextLost=e=>{e.preventDefault(),this._contextLost=!0,this.gl&&(Yn(this.gl),$.delete(this.gl)),h.error(`WebGL2 context lost — likely GPU out of memory. Reduce maxChunkResidencyBytes or use a coarser level.`)},this._handleContextRestored=()=>{h.info(`WebGL2 context restored — rebuilding the view.`),this.onContextLost?.()},this.meshPipelines={phong:!0,flat:!0,harmonics:!0,silhouette:!0,rim:!0,crevice:!0,crosscut:!0,crosscut2:!0,matte:!0,studio:!0,toon:!0,outline:!0,vertexColor:!0},this.volumeRenderer=new Ei(dt(n.matcaps)),this.sliceRenderer.setDrawingStore(this.volumeRenderer.drawingStore)}async init(){await this._initWebGL2(),await this._createResources(),await this._createPipelines(),await this._updateBindings()}_initGL(e,t){let n=this.options.bounds,r=!!n&&(n[0][0]!==0||n[0][1]!==0||n[1][0]!==1||n[1][1]!==1),i=e.getContext(`webgl2`,{alpha:!0,antialias:t,preserveDrawingBuffer:r});if(!i)throw Error(`Unable to initialize WebGL2. Your browser may not support it.`);return{gl:i,max2D:i.getParameter(i.MAX_TEXTURE_SIZE),max3D:i.getParameter(i.MAX_3D_TEXTURE_SIZE)}}async _initWebGL2(){let e=this._initGL(this.canvas,this.isAntiAlias);this.gl=e.gl;let t=this.gl;this.max2D=e.max2D,this.max3D=e.max3D,this.canvas.addEventListener(`webglcontextlost`,this._handleContextLost),this.canvas.addEventListener(`webglcontextrestored`,this._handleContextRestored);let n=``,r=``,i=t.getExtension(`WEBGL_debug_renderer_info`);i&&(r=t.getParameter(i.UNMASKED_VENDOR_WEBGL),n=t.getParameter(i.UNMASKED_RENDERER_WEBGL)),h.info(`WebGL2 ${n} :: ${r} - maxTexture 2D:${this.max2D} 3D:${this.max3D} antiAlias:${this.isAntiAlias} ${ne}`),this.boxLineRenderer.init(t),this.compassRenderer.init(t),this.polygonRenderer.init(t),this.polygon3DRenderer.init(t),this.colorbarRenderer.init(t),this.thumbnailRenderer.init(t),await this.fontRenderer.init(t,this.options.font),Mn(t);let a=$.get(t)??/* @__PURE__ */ new Set;$.set(t,a.add(this)),this.sliceRenderer.init(t),this.slidePlaneRenderer.init(t),t.enable(t.DEPTH_TEST),t.depthFunc(t.LESS),t.clearDepth(1),t.frontFace(t.CCW),t.enable(t.BLEND),A(t),t.enable(t.CULL_FACE),t.cullFace(t.BACK)}async _createResources(){let e=this.gl;if(!e)return;let{chunkLimit:t,chunkResidencyBytes:n}=this._resolveChunkOptions(this.max3D);await this.volumeRenderer.init(e,t,n),this._applyChunkFadeMs();let r=Nn(e,`phong`);this.crosshairRenderer.init(e,r.aPosition,r.aNormal,r.aColor),this._createOrientCube(e)}_createOrientCube(e){let{vertexData:t,indices:n}=this._createOrientCubeGeometry(),r=e.createVertexArray();if(!r)return;e.bindVertexArray(r);let i=e.createBuffer();if(!i){e.bindVertexArray(null);return}e.bindBuffer(e.ARRAY_BUFFER,i),e.bufferData(e.ARRAY_BUFFER,t,e.STATIC_DRAW);let a=Nn(e,`vertexColor`);H(e,a.aPosition,a.aNormal,a.aColor);let o=e.createBuffer();o?(e.bindBuffer(e.ELEMENT_ARRAY_BUFFER,o),e.bufferData(e.ELEMENT_ARRAY_BUFFER,n,e.STATIC_DRAW),e.bindVertexArray(null),this.orientCubeGpu={vao:r,vertexBuffer:i,indexBuffer:o,indexCount:n.length}):e.bindVertexArray(null)}async _createPipelines(){}_updateBindings(e={}){return this.updateBindGroups(e)}get bench(){return this._bench||=new Pt(this),this._bench}_getDevice(){return this.gl}_isDeviceLost(e){return this._contextLost||e.isContextLost()}_checkRenderReady(){let e=this.gl;return!e||this._contextLost||e.isContextLost()?`skip`:this.isBusy?`retry`:`ok`}_glBoundsY(){return this.canvas.height-this._boundsOffsetY-this._boundsHeight}_prepareFrameTarget(){return this.gl}_renderThumbnail(e,t){let n=this._glBoundsY();this._isSubCanvasBounds&&(e.enable(e.SCISSOR_TEST),e.scissor(this._boundsOffsetX,n,this._boundsWidth,this._boundsHeight)),e.viewport(this._boundsOffsetX,n,this._boundsWidth,this._boundsHeight);let r=t.scene.backgroundColor;e.clearColor(r[0],r[1],r[2],r[3]),e.clear(e.COLOR_BUFFER_BIT|e.DEPTH_BUFFER_BIT),this.thumbnailRenderer.draw(e),this._isSubCanvasBounds&&e.disable(e.SCISSOR_TEST)}_setColorbarContentRect(e,t){this.colorbarRenderer.setContentRect(t)}_beginMainPass(e,t){let n=this._glBoundsY();this._isSubCanvasBounds&&(e.enable(e.SCISSOR_TEST),e.scissor(this._boundsOffsetX,n,this._boundsWidth,this._boundsHeight)),e.viewport(this._boundsOffsetX,n,this._boundsWidth,this._boundsHeight);let r=t.scene.backgroundColor;return e.clearColor(r[0],r[1],r[2],r[3]),e.clear(e.COLOR_BUFFER_BIT|e.DEPTH_BUFFER_BIT),e}_ensureCinematic(e){return this.cinematicRenderer.ensure(e)}_prepareCinematic(e,t,n,r,i,a,o){return this.cinematicRenderer.prepare(t,n,r,i,a,o)}_tileRect(e){return[this._boundsOffsetX+e[0],this.canvas.height-this._boundsOffsetY-e[1]-e[3],e[2],e[3]]}_setTileViewport(e,t){let n=this._tileRect(t);e.viewport(n[0],n[1],n[2],n[3])}_afterBindTileVolume(e){}_drawChunkedSliceFloor(e,t,n,r,i,a,o,s,c,l,u){this.sliceRenderer.draw(e,r,this.volumeRenderer.overlayTexture,n,i,a,o,s,c,l,1,this.volumeRenderer.paqdTexture,this.volumeRenderer.paqdLutTexture,0,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader,u,-1,!0)}_drawChunkedSliceTile(e,t,n,r,i,a,o,s,l,u,d,f,p){this.sliceRenderer.draw(e,a,r.overlayChunks?r.overlayChunks[i]:this.volumeRenderer.overlayTexture,n,o,s,l,u,d,f,1,r.paqdChunks?r.paqdChunks[i]:this.volumeRenderer.paqdTexture,this.volumeRenderer.paqdLutTexture,p,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader,c(r.plan,i),i,!1,this.volumeRenderer.activeChunkedSliceFade(i))}_drawSingleSlice(e,t,n,r,i,a,o,s,c,l){this.sliceRenderer.draw(e,this.volumeRenderer.volumeTexture,this.volumeRenderer.overlayTexture,n,r,i,a,o,s,c,1,this.volumeRenderer.paqdTexture,this.volumeRenderer.paqdLutTexture,l,this.model.volume.paqdUniforms,this.model.volume.isV1SliceShader)}_drawCinematicTile(e,t){this.cinematicRenderer.draw(t)}_drawVolume3D(e,t,n,r,i,a,o,s,c){let l=this.model;this.volumeRenderer.draw(e,n,r,i,a,o,l.volume.illumination,s,l.scene.clipPlaneColor,l.clipPlanes,l.scene.isClipPlaneCutaway,l.volume.paqdUniforms,l.volume.transmittanceCutoff,c)}_drawOverlayChunked3D(e,t,n,r,i,a,o,s){let c=this.model;this.volumeRenderer.drawOverlayChunked(e,n,r,i,a,o,c.volume.illumination,s,c.scene.clipPlaneColor,c.clipPlanes,c.scene.isClipPlaneCutaway,c.volume.paqdUniforms,c.volume.transmittanceCutoff)}_drawTileCrosshair(e,t,n,r,i,a,o,s){return this.crosshairRenderer.update(this.model,i),this.crosshairRenderer.draw(e,a,o,r),s>0&&this.crosshairRenderer.drawXRay(e,a,o,r,s),0}_drawTileMeshes(e,t,n,r,i,a,o,s,c,l,u,d,f,p,m,h){l&&e.depthRange(0,Le);for(let t of a){let n=this._getMeshGpu(t);if(!n)continue;let r=t.opacity??1,i=u&&n.sliceShaderType?n.sliceShaderType:n.shaderType;Kn(e,t,n,i===`crosscut2`?o:s,c,r,i,d,f)}if(l&&e.depthRange(0,1),p>0&&(h>=0&&this.crosshairRenderer.drawXRay(e,m,c,r,p),a.length>0)){l&&e.depthRange(0,Le);for(let t of a){let n=this._getMeshGpu(t);n&&Kn(e,t,n,s,c,(t.opacity??1)*p,u&&n.sliceShaderType?n.sliceShaderType:n.shaderType,d,f,!0)}l&&e.depthRange(0,1)}}_drawAnnotations3D(e,t,n){this.polygon3DRenderer.draw(e,t,n),this.polygon3DRenderer.drawXRay(e,t,n,.5),this.polygon3DRenderer.endPasses(e)}_drawSlidePlane(e,t,n,r){this.slidePlaneRenderer.draw(e,t,n,r.slide,r.pixelToWorld),r.annotation&&this.slidePlaneRenderer.drawAnnotation(e,t,r.annotation)}_canDrawOrientCube(){return this.orientCubeGpu!==null}_drawOrientCube(e,t,n){let r=this.orientCubeGpu;r&&(Gn(e,`vertexColor`,n,Ie(),1),e.disable(e.DEPTH_TEST),e.enable(e.CULL_FACE),e.cullFace(e.BACK),e.bindVertexArray(r.vao),e.drawElements(e.TRIANGLES,r.indexCount,e.UNSIGNED_INT,0),e.bindVertexArray(null),e.enable(e.DEPTH_TEST))}_drawCompasses(e,t){this.compassRenderer.draw(e,t,[this._boundsOffsetX,this.canvas.height-this._boundsOffsetY])}_setFullViewport(e){e.viewport(this._boundsOffsetX,this._glBoundsY(),this._boundsWidth,this._boundsHeight)}_drawColorbars(e){this.colorbarRenderer.draw(e,null)}_drawPolygonsAndText(e,t,n){t&&this.polygonRenderer.draw(e,t),this.fontRenderer.draw(e,n)}_drawLinesAndBoxes(e,t,n,r){let i=this._boundsOffsetX,a=this._boundsWidth,o=this._boundsHeight,s=this._glBoundsY();this.lineRenderer.draw(e,t,a,o),n&&(this.boxLineRenderer.draw(e,n,r,[i,s,a,o]),e.viewport(i,s,a,o),this._isSubCanvasBounds?e.scissor(i,s,a,o):e.disable(e.SCISSOR_TEST))}_finishFrame(e,t){this.overlayDraw&&this.overlayDraw({handle:{backend:`webgl2`,gl:e},bounds:{x:this._boundsOffsetX,y:this._boundsOffsetY,width:this._boundsWidth,height:this._boundsHeight},dpr:this._dpr,settled:t}),this._isSubCanvasBounds&&e.disable(e.SCISSOR_TEST),ot(),we()}_scheduleCinematicRefine(e){let t=e.fenceSync(e.SYNC_GPU_COMMANDS_COMPLETE,0);e.flush();let n=()=>{let e=this.gl;this._contextLost||e?.isContextLost()?this._cinematicScheduled=!1:e&&t&&e.getSyncParameter(t,e.SYNC_STATUS)!==e.SIGNALED?requestAnimationFrame(n):(e&&t&&e.deleteSync(t),this._cinematicScheduled=!1,this.render())};requestAnimationFrame(n)}_buildColorbars(e){this.colorbarRenderer.buildColorbars(e,this.model.collectColorbars(),this.model.scene.backgroundColor)}_clearOverlay(e){this.volumeRenderer.clearOverlay(e)}_maskOverlayByBackground(e,t){t.dimsRAS&&this.volumeRenderer.maskOverlayByBackground(e,[t.dimsRAS[1],t.dimsRAS[2],t.dimsRAS[3]])}_destroyDrawing(e){e&&this.volumeRenderer.destroyDrawing(e)}_writeMeshVertices(e,t,n){return In(e,t,n)}_uploadMeshGpu(e,t,n,r,i){return{...Fn(e,t,{shaderType:n,sliceShaderType:r}),uploadStamp:i}}_destroyMeshGpu(e,t){e&&Jn(e,t)}async _runDepthPick(e,t,n,r,i,a,o,s,c,l,u,d){let f=t.leftTopWidthHeight,p=this.model,m=this.canvas.height,g=this._boundsOffsetX,_=this._boundsOffsetY;e.viewport(g+f[0],m-_-f[3]-f[1],f[2],f[3]);let v=g+Math.floor(r),y=m-_-Math.floor(i)-1;if(e.enable(e.SCISSOR_TEST),e.scissor(v,y,1,1),e.clearColor(0,0,0,0),e.clear(e.COLOR_BUFFER_BIT|e.DEPTH_BUFFER_BIT),u){let t=c[0];t?.matRAS&&t.volScale&&this.volumeRenderer.drawDepthPick(e,a,t.matRAS,t.volScale,s,p.clipPlanes,p.scene.isClipPlaneCutaway,Math.min(c.length,2),p.volume.paqdUniforms,+!l)}for(let t of d){let n=this._getMeshGpu(t);n&&qn(e,n,a)}let b=/* @__PURE__ */ new Uint8Array(4);e.readPixels(v,y,1,1,e.RGBA,e.UNSIGNED_BYTE,b),e.disable(e.SCISSOR_TEST);let x=p.scene.backgroundColor;if(e.clearColor(x[0],x[1],x[2],x[3]),b[3]===0)return null;let S=b[0]/255+b[1]/65025+b[2]/16581375,C=b[3]<200;return h.debug(`depthPick: pixel=[${b[0]},${b[1]},${b[2]},${b[3]}] depth=${S} isMesh=${C}`),{depth:S,isMesh:C}}resize(){if(!this.gl)return;let e=i(this.forceDevicePixelRatio);this._dpr=e;let t=this.canvas.getBoundingClientRect(),n=Math.max(1,Math.floor(t.width*e)),r=Math.max(1,Math.floor(t.height*e));this.canvas.width!==n&&(this.canvas.width=n),this.canvas.height!==r&&(this.canvas.height=r),this._computeBoundsPixels();let a=this._boundsWidth,o=this._boundsHeight;this.polygonRenderer.resize(this.gl,a,o),this.fontRenderer.resize(this.gl,a,o,e,this.model.ui.fontScale,this.model.ui.fontMinSize),this.colorbarRenderer.resize(this.gl,a,o,this.fontRenderer.fontPx),this.thumbnailRenderer.resize(this.gl,a,o),this.render()}destroy(){this.canvas.removeEventListener(`webglcontextlost`,this._handleContextLost),this.canvas.removeEventListener(`webglcontextrestored`,this._handleContextRestored),this.onChunkStream=null;let e=this.gl;if(!e)return;this._destroyMeshResources(),this.crosshairRenderer.destroy(),this.orientCubeGpu&&=(Jn(e,this.orientCubeGpu),null),this.fontTexture&&e.deleteTexture(this.fontTexture),this.fontTexture=null,this._bench?.destroy(),this._bench=null,this.volumeRenderer.destroy(),this.lineRenderer.destroy(),this.boxLineRenderer.destroy(),this.compassRenderer.destroy(),this.polygonRenderer.destroy(),this.polygon3DRenderer.destroy(),this.fontRenderer.destroy(),this.colorbarRenderer.destroy(),this.thumbnailRenderer.destroy(),this.cinematicRenderer.destroy(),this.sliceRenderer.destroy(),this.slidePlaneRenderer.destroy();let t=$.get(e);t?.delete(this),t?.size||Yn(e),this.gl=null}},Vi={kind:`webgl2`,async create(e,{antialias:t,preserveDrawingBuffer:n,maxRawPoolBytes:r,maxTileTextureBytes:i}){let a=e.getContext(`webgl2`,{alpha:!1,antialias:t,preserveDrawingBuffer:n});if(!a)return null;let o=new Nt({maxRawPoolBytes:r,maxTileTextureBytes:i});try{o.init(a)}catch(e){try{o.destroy()}catch(e){h.warn(`slide renderer teardown after a failed init threw`,e)}throw e}return o}},Hi=(e,t)=>y([Vi],e,t);export{Nt as i,Vi as n,Bi as r,Hi as t};