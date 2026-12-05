/* WebGL2 renderer for the landing page's particle field (see landingField.ts for what the shapes mean). One draw call for all
   points: every point carries its seeds and its place on the globe, and the vertex shader works out where it is from the scroll
   stage and the time, the same way place() does in JavaScript. Works on a page canvas or an OffscreenCanvas in a worker.
   The look: on the globe, square points in their type's colour, the front signals edged in white; in the later shapes, round
   points, sharp at the front and dissolving into an ordered dither towards the back, with pink, the only light, glowing.
   Behind the points: a soft pink and lilac light. */
import { type Field, type FrameState, PALETTE, POP, POP_LEN, view } from "./landingField";

const BAYER = `float bayer8(vec2 f){ivec2 p=ivec2(mod(floor(f),8.));int x=p.x,y=p.y,xy=x^y;
  int v=((xy&1)<<5)|((y&1)<<4)|((xy&2)<<2)|((y&2)<<1)|((xy&4)>>1)|((y&4)>>2);return(float(v)+.5)/64.;}`;
const pal = PALETTE.map((c) => `vec3(${c.map((v) => (v / 255).toFixed(4)).join(",")})`).join(",");

// Mirrors target(), fun(), flow() and place() in landingField.ts.
const VS = `#version 300 es
precision highp float;
layout(location=0) in vec4 aSeed;
layout(location=1) in vec4 aGlobe;
uniform float uT,uPs,uStill,uSizeK,uDpr;
uniform vec4 uC;
uniform vec2 uCenter,uRes;
uniform float uR;
uniform vec3 uPush;
out vec4 vCol;
out float vBlur,vPink,vSq,vRing,vInner;
const float TAU=6.2831853;
const vec3 PAL[${PALETTE.length}]=vec3[${PALETTE.length}](${pal});
const float BLUR[5]=float[5](0.,.55,.45,.25,0.);
struct T{vec3 p;float a;float col;float size;};
float funY(float u){return -.66+u*1.18;}
float funR(float u){return .9-.78*u;}
void fun(float r,float k,float q,float t,out vec3 p,out float a,out float s){
  float u=mod(r/.066+t*.05,1.),fg=q<.33?8.:1.+floor((q-.33)/.67*7.),ug=fg/8.,sp=k*TAU+t*.15;
  if(u<ug){float rad=funR(min(u,.9)),yy=funY(min(u,.9));if(u>.9){float e=(u-.9)/.1;rad*=1.-e*.9;yy+=e*e*.38;}float an=sp+u*9.;
    p=vec3(cos(an)*rad,yy,sin(an)*rad);a=min(1.,u/.06)*(u>.96?(1.-u)/.04:1.);s=(fg>7.&&u>.875)?2.:0.;}
  else{float d=u-ug,a2=sp+ug*9.,ra=funR(ug)+d*2.2;p=vec3(cos(a2)*ra,funY(ug)+d*d*28.,sin(a2)*ra);a=max(0.,1.-d/.12);s=1.;}
}
T target(int st){
  float r=aSeed.x,k=aSeed.y,q=aSeed.z,cl=aSeed.w;vec3 g=aGlobe.xyz;float kind=aGlobe.w;
  bool sig=r<.07;float tc=k<.25?4.:3.;T o;
  if(st==0){float b=1.+sin(uT*1.1+k*30.)*.015,ph=mod(uT/${POP}.+q*7.31,1.)*${POP}.,u=sig&&ph<${POP_LEN}?ph/${POP_LEN}:1.;
    o.p=g*b;o.a=kind>.5?(sig?smoothstep(0.,1.,u*4.):.18+.4*q):0.;int ty=int(floor(k*4.))%4;
    o.col=sig?(ty==0?4.:ty==1?6.:ty==2?7.:8.):r<.3?9.:10.;o.size=sig?2.1*(1.+1.3*(1.-u)*(1.-u)):1.;return o;}
  if(st==1){if(r<.3){float a=k*TAU+uT*.22,w=(q-.5)*.14+(r<.12?-.06:0.);o.p=vec3(cos(a)*(.98+w),(q-.5)*.05+sin(a*3.+uT)*.02,sin(a)*(.98+w));o.a=.95;o.col=sig?tc:0.;o.size=sig?1.5:1.;}
    else{o.p=vec3(g.x*1.3,1.9+g.y*.5,g.z*1.3);o.a=0.;o.col=5.;o.size=1.;}return o;}
  if(st==2){float ca=cl/7.*TAU+uT*.07;vec3 c=vec3(cos(ca)*.82,0.,sin(ca)*.82);
    if(r<.066){float u=k*TAU+uT*.6,v=acos(2.*q-1.),rad=cl<.5?.13:.1;o.p=c+rad*vec3(sin(v)*cos(u),cos(v),sin(v)*sin(u));o.a=1.;o.col=tc;o.size=1.6;}
    else{o.p=c;o.a=0.;o.col=0.;o.size=1.;}return o;}
  if(st==3){if(r<.066){vec3 p;float a,s;fun(r,k,q,uT,p,a,s);o.p=p;o.a=a;o.col=s>1.5?4.:s>.5?5.:0.;o.size=s>1.5?1.35:1.15;}
    else{o.p=vec3(0.,funY(0.),0.);o.a=0.;o.col=0.;o.size=1.;}return o;}
  if(r<.066&&q<.33){o.p=vec3((k-.5)*.2,(q/.33-.5)*.2,0.);o.a=1.;o.col=4.;o.size=1.3;}
  else{o.p=vec3((k-.5)*.03,(q-.5)*.03,0.);o.a=0.;o.col=4.;o.size=1.;}
  return o;
}
void main(){
  int st=min(3,int(floor(uPs)));float fr=uPs-float(st);if(uPs>=4.){st=3;fr=1.;}
  float r=aSeed.x,k=aSeed.y,q=aSeed.z,stg=smoothstep(0.,1.,(fr-k*.22)/.78);
  T A=target(st),B=target(st+1);
  vec3 p=mix(A.p,B.p,stg);
  float amp=uStill>.5?0.:sin(3.14159265*stg)*.3;
  if(amp>0.){vec3 n=vec3(cos(p.z*2.3+uT*.9+q*6.3)+.5*sin(p.y*4.1-uT*.6+k*6.3),cos(p.x*2.1+uT*.8+k*6.3)+.5*sin(p.z*3.7-uT*.5+r*6.3),
    cos(p.y*2.7+uT*.7+r*6.3)+.5*sin(p.x*3.9-uT*.7+q*6.3));p+=n*amp;}
  float alpha=mix(A.a,B.a,stg);
  if(alpha<.01){gl_Position=vec4(2.,2.,2.,1.);gl_PointSize=0.;return;}
  vec3 col=mix(PAL[int(A.col)],PAL[int(B.col)],stg);
  float sq=1.-smoothstep(0.,.6,uPs);                    // square on the globe, round after
  float pink=((A.col>3.5&&A.col<4.5?1.-stg:0.)+(B.col>3.5&&B.col<4.5?stg:0.))*(1.-sq);
  float size=mix(A.size,B.size,stg),bl=mix(BLUR[st],BLUR[st+1],smoothstep(0.,1.,fr));
  float x1=p.x*uC.x-p.z*uC.y,z1=p.x*uC.y+p.z*uC.x,y1=p.y*uC.z-z1*uC.w,z2=p.y*uC.w+z1*uC.z,pz=1./(1.+z2*.42);
  vec2 s=uCenter+vec2(x1,y1)*uR*pz;
  float dep=(1.-z2)/2.,blur=clamp((z2+.2)*1.25,0.,1.)*bl*(1.-pink);
  vec2 dv=s-uPush.xy;float dl=length(dv);
  if(uPush.z>0.&&dl<120.&&dl>.01)s+=dv/dl*pow(1.-dl/120.,2.)*28.*uPush.z*(1.-sq);   // on the globe the pointer reads, it does not push
  float db=min(1.,.22+dep*.85);   // on the globe the front grows a little: depth
  float px=(1.25+dep*2.1)*size*uSizeK*(1.+blur*1.8)*mix(1.,max(1.,.8+.45*dep),sq);
  float ring=(r<.07&&aGlobe.w>.5&&dep>.55)?.9*clamp(1.-uPs/.8,0.,1.):0.;   // the front signals, edged in white
  vCol=vec4(col,alpha*db*(1.-blur*.45));vBlur=blur;vPink=pink;vSq=sq;vRing=ring;
  float full=px*(1.+pink*1.6)+(ring>0.?2.:0.);vInner=ring>0.?px/full:1.;
  gl_PointSize=full*uDpr;
  gl_Position=vec4(s.x/uRes.x*2.-1.,1.-s.y/uRes.y*2.,0.,1.);
}`;
const FS = `#version 300 es
precision mediump float;
in vec4 vCol;in float vBlur,vPink,vSq,vRing,vInner;
uniform float uDither;
out vec4 o;
${BAYER}
void main(){
  vec2 q=gl_PointCoord*2.-1.;
  if(vRing>0.){if(max(abs(q.x),abs(q.y))>vInner){float w=vRing*vCol.a;o=vec4(w,w,w,w);return;}q/=vInner;}
  float d=mix(length(q),max(abs(q.x),abs(q.y)),vSq);if(d>1.)discard;
  float dd=d*(1.+vPink*1.6),soft=mix(mix(.32,.18,vSq),.95,vBlur),cov=1.-smoothstep(1.-soft,1.,dd);
  float th=bayer8(gl_FragCoord.xy/uDither),dith=step(th,cov*(1.-vBlur*.3));
  float a=mix(cov,dith,smoothstep(.12,.4,vBlur))*vCol.a;
  float halo=pow(1.-d,2.)*.42*vPink*vCol.a;
  a=max(a,halo);
  o=vec4(vCol.rgb*a,a);
}`;
// the light behind the form: pink at the centre into lilac
const BVS = `#version 300 es
precision highp float;
layout(location=0) in vec2 aPos;
uniform vec2 uRes;
out vec2 vP;
void main(){vP=aPos;gl_Position=vec4(aPos.x/uRes.x*2.-1.,1.-aPos.y/uRes.y*2.,0.,1.);}`;
const BFS = `#version 300 es
precision highp float;
in vec2 vP;
uniform vec2 uCenter;uniform float uR,uCore;
out vec4 o;
void main(){
  float l=length(vP-uCenter)/(uR*1.25);
  vec3 pink=vec3(.949,.035,.431),lil=vec3(.722,.49,1.);
  float a0=.05+.14*uCore,a1=.1+.05*uCore;vec4 c;
  if(l<.45){float u=l/.45;c=vec4(mix(pink,lil,u),mix(a0,a1,u));}
  else c=vec4(lil,a1*(1.-clamp((l-.45)/.55,0.,1.)));
  o=vec4(c.rgb*c.a,c.a);
}`;

export type GLRenderer = { render(t: number, s: FrameState): void; resize(W: number, H: number, dpr: number): void; setCount(n: number): void; readonly n: number; lost(): boolean };
type Canvas = HTMLCanvasElement | OffscreenCanvas;

function program(gl: WebGL2RenderingContext, vs: string, fs: string) {
  const p = gl.createProgram()!;
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]] as const) {
    const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error("landing shader: " + gl.getShaderInfoLog(s));
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("landing program: " + gl.getProgramInfoLog(p));
  return p;
}

/** null when WebGL2 is not available (the caller falls back). */
export function createGL(canvas: Canvas, field: Field): GLRenderer | null {
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, powerPreference: "low-power" }) as WebGL2RenderingContext | null;
  if (!gl) return null;
  let isLost = false;
  (canvas as HTMLCanvasElement).addEventListener?.("webglcontextlost", (e: Event) => { e.preventDefault(); isLost = true; });
  let pts: WebGLProgram, bg: WebGLProgram;
  try { pts = program(gl, VS, FS); bg = program(gl, BVS, BFS); } catch (e) { console.error(e); return null; }
  const U = (p: WebGLProgram, names: string[]) => Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(p, n)]));
  const up = U(pts, ["uT", "uPs", "uStill", "uSizeK", "uDpr", "uC", "uCenter", "uRes", "uR", "uPush", "uDither"]);
  const ub = U(bg, ["uRes", "uCenter", "uR", "uCore"]);
  const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
  for (const [loc, data] of [[0, field.seed], [1, field.globe]] as const) {
    const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 4, gl.FLOAT, false, 0, 0);
  }
  const bvao = gl.createVertexArray(); gl.bindVertexArray(bvao);
  const quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const quadData = new Float32Array(12);
  gl.bindVertexArray(null);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  let W = 1, H = 1, dpr = 1, count = field.n;
  const sm = (x: number) => { x = Math.max(0, Math.min(1, x)); return x * x * (3 - 2 * x); };
  return {
    get n() { return count; },
    lost: () => isLost || gl.isContextLost(),
    setCount(n) { count = Math.max(1, Math.min(field.n, n)); },
    resize(w, h, d) { W = w; H = h; dpr = d; canvas.width = Math.max(1, Math.round(w * d)); canvas.height = Math.max(1, Math.round(h * d)); gl.viewport(0, 0, canvas.width, canvas.height); },
    render(t, s) {
      if (isLost) return;
      const v = view(t, s.ps, s.mx, s.my, s.still), R = s.R * v.scale;
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      // light and shading, only in the box around the form
      const ext = R * 1.3, x0 = Math.max(0, s.cx - ext), x1 = Math.min(W, s.cx + ext), y0 = Math.max(0, s.cy - ext), y1 = Math.min(H, s.cy + ext);
      if (x1 > x0 && y1 > y0) {
        gl.useProgram(bg); gl.bindVertexArray(bvao);
        quadData.set([x0, y0, x1, y0, x0, y1, x0, y1, x1, y0, x1, y1]); gl.bindBuffer(gl.ARRAY_BUFFER, quad); gl.bufferData(gl.ARRAY_BUFFER, quadData, gl.DYNAMIC_DRAW);
        gl.uniform2f(ub.uRes, W, H); gl.uniform2f(ub.uCenter, s.cx, s.cy); gl.uniform1f(ub.uR, R);
        gl.uniform1f(ub.uCore, sm((s.ps - 2.4) / 1.4));
        gl.drawArrays(gl.TRIANGLES, 0, 6);
      }
      gl.useProgram(pts); gl.bindVertexArray(vao);
      gl.uniform1f(up.uT, t); gl.uniform1f(up.uPs, s.ps); gl.uniform1f(up.uStill, s.still ? 1 : 0); gl.uniform1f(up.uSizeK, s.mob ? .95 : 1);
      gl.uniform1f(up.uDpr, dpr); gl.uniform4f(up.uC, v.c[0], v.c[1], v.c[2], v.c[3]); gl.uniform2f(up.uCenter, s.cx, s.cy);
      gl.uniform2f(up.uRes, W, H); gl.uniform1f(up.uR, R); gl.uniform3f(up.uPush, s.px, s.py, s.push); gl.uniform1f(up.uDither, dpr);
      gl.drawArrays(gl.POINTS, 0, count);
      gl.bindVertexArray(null);
    },
  };
}

/** Lowers the quality when frames are slow: after 30 settling frames, if the slowest 5% of the next 90 take over 22 ms, draw
    60% of the points (then 35%) at a lower resolution. Returns the new level when it changes. */
export function adaptive() {
  let n = 0, last = 0, level = 0; const gaps: number[] = [];
  return (now: number): number | null => {
    if (last) { const g = now - last; if (g < 250) { n++; if (n > 30) gaps.push(g); } }      // a long gap is a pause (tab hidden), not a slow frame
    last = now;
    if (gaps.length < 90 || level >= 2) return null;
    gaps.sort((a, b) => a - b); const p95 = gaps[Math.floor(gaps.length * .95)]; gaps.length = 0; n = 0;
    if (p95 > 22) { level++; return level; }
    return null;
  };
}
export const QUALITY = [{ share: 1, dpr: 2 }, { share: .6, dpr: 1.25 }, { share: .35, dpr: 1 }];
