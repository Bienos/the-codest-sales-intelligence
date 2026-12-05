// @ts-nocheck
import { tr } from "../locale";

export function startMark(cv: HTMLCanvasElement | null): () => void {

  // The Codest logo at the end of the page, unchanged (the official file); example signals drift in from the edges and fade
  // into it, and it glows softly each time one lands. Paused while off screen; with reduced motion only the logo is drawn.
  if(!cv)return function(){};var ctx=cv.getContext('2d'),W,H,dpr,still=matchMedia('(prefers-reduced-motion: reduce)').matches;
  var on=false,alive=true,raf=0,logo=new Image(),ready=false,LA=144/36;logo.onload=function(){ready=true};logo.src='/brand/logo-white.svg';
  var LAB=[[tr('Tender'),tr('London'),0],[tr('Hiring'),tr('Warsaw'),1],[tr('New CTO'),'Oslo',3],[tr('Vendor change'),tr('Vienna'),2],[tr('Tender'),'Berlin',0],[tr('Hiring'),tr('Stockholm'),1],[tr('Regulator'),tr('Zurich'),3],[tr('Funding'),'Bergen',2]];
  var COLS=['242,9,110','138,79,224','184,125,255','255,122,180'],chips=[],dust=[],k=0,next=0,glow=0,T0=performance.now();
  function sm(x){x=Math.max(0,Math.min(1,x));return x*x*(3-2*x)}
  function rr(x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath()}
  function build(){dpr=Math.min(2,devicePixelRatio||1);W=cv.clientWidth;H=cv.clientHeight;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
    dust=[];for(var n=0;n<120;n++)dust.push({x:Math.random()*W,y:Math.random()*H,d:Math.random()});chips=[];if(still)draw(0)}
  function spawn(t,lw,lh){var a=Math.random()*6.283,L=LAB[k++%LAB.length],ex=Math.cos(a),ey=Math.sin(a);
    chips.push({x0:W/2+ex*(W/2-70),y0:H/2+ey*(H/2-40),x1:W/2+ex*lw*.78,y1:H/2+ey*lh*1.1,b:(Math.random()-.5)*120,t0:t,dur:3.6+Math.random()*1.4,L:L})}
  function draw(t){var cx=W/2,cy=H/2,lw=Math.min(W*.66,330),lh=lw/LA;
    if(!still&&t>next){spawn(t,lw,lh);next=t+.9+Math.random()*.7}
    ctx.clearRect(0,0,W,H);
    dust.forEach(function(p){ctx.fillStyle='rgba(158,162,214,.3)';ctx.fillRect(p.x+Math.sin(t*.5+p.d*20)*10,p.y+Math.cos(t*.4+p.d*20)*10,1.5,1.5)});
    glow*=.96;var g=ctx.createRadialGradient(cx,cy,0,cx,cy,lw*.75);g.addColorStop(0,'rgba(242,9,110,'+(.1+.3*glow)+')');g.addColorStop(.5,'rgba(184,125,255,'+(.06+.1*glow)+')');g.addColorStop(1,'rgba(242,9,110,0)');ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
    ctx.font='600 12px "Inter Tight",sans-serif';
    chips=chips.filter(function(ch){var u=(t-ch.t0)/ch.dur;if(u>=1){glow=Math.min(1,glow+.5);return false}
      var e=u*u*(3-2*u),mx=(ch.x0+ch.x1)/2+ch.b,my=(ch.y0+ch.y1)/2-ch.b*.4,x=(1-e)*(1-e)*ch.x0+2*(1-e)*e*mx+e*e*ch.x1,y=(1-e)*(1-e)*ch.y0+2*(1-e)*e*my+e*e*ch.y1;
      var sc=1-sm((u-.5)/.5)*.7,a=sm(u/.15)*(1-sm((u-.62)/.38)),txt=ch.L[0]+' · '+ch.L[1],tw=ctx.measureText(txt).width+24;
      x=Math.max(tw*sc/2+4,Math.min(W-tw*sc/2-4,x));     // never cut by the edge of the canvas
      ctx.save();ctx.translate(x,y);ctx.scale(sc,sc);ctx.fillStyle='rgba(255,255,255,'+(.1*a)+')';rr(-tw/2,-12,tw,24,12);ctx.fill();ctx.strokeStyle='rgba(255,255,255,'+(.22*a)+')';ctx.lineWidth=1;ctx.stroke();
      ctx.fillStyle='rgba('+COLS[ch.L[2]]+','+a+')';ctx.fillRect(-tw/2+10,-3,6,6);ctx.fillStyle='rgba(255,255,255,'+(.92*a)+')';ctx.fillText(txt,-tw/2+20,4);ctx.restore();return true});
    if(ready)ctx.drawImage(logo,cx-lw/2,cy-lh/2,lw,lh)}
  function frame(now){draw((now-T0)/1000);if(on&&alive&&!still)raf=requestAnimationFrame(frame)}
  logo.addEventListener('load',function(){if(still)draw(0)});
  var io=new IntersectionObserver(function(es){var v=es[0].isIntersecting;if(v&&!on){on=true;raf=requestAnimationFrame(frame)}on=v});io.observe(cv);
  addEventListener('resize',build);build();
  return function(){alive=false;cancelAnimationFrame(raf);io.disconnect();removeEventListener('resize',build)};

}
