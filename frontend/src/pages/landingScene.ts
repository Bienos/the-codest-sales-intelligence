// @ts-nocheck
/* The two canvases on the landing page (pages/Landing.tsx), kept as close as possible to the approved mockup.
   startScene: a slowly turning sphere of market signals that, as the page scrolls, settles into an orbit (proof),
   seven programmes (context), a vortex through seven gates (selection) and finally one pink square (the next step).
   startMark: pixels that gather into The Codest mark at the end of the page.
   Both return a cleanup function; all numbers and names they draw are examples. */
import { tr } from "../locale";

export function startScene(root: HTMLElement): () => void {

  var cv=root.querySelector('#lp-cv'),ctx=cv.getContext('2d'),scr=root.querySelector('#lp-scrolly'),dots=root.querySelectorAll('#lp-prog i');var raf=0,alive=true,field=root.querySelector('.lp-field'),hero=root.querySelector('.lp-hero'),lastAct=-1,chs=[].slice.call(root.querySelectorAll('.lp-chapters > .lp-ch'));
  var still=matchMedia('(prefers-reduced-motion: reduce)').matches,mob=innerWidth<900;
  var N=mob?1500:3000,P=[],W,H,dpr,R,GUT=24,cx=null,cy=null;
  function h(n){var x=Math.sin(n*12.9898+78.233)*43758.5453;return x-Math.floor(x)}
  var GA=Math.PI*(3-Math.sqrt(5)),TAU=6.2832;
  var PROG=['BANK AG · CORE','PAY AS · SERIES B','INSURANCE · CLOUD','FINTECH · HIRING','AGENCY · TENDER','BANK SA · DATA','LEASING · RENEWAL'];
  var TAGS=['TENDER · LONDON','NEWSROOM · VIENNA','JOB ADS · WARSAW','REGULATOR · OSLO','TRADE NEWS · BERLIN','FUNDING · BERGEN'];
  for(var i=0;i<N;i++){var y=1-(i/(N-1))*2,rr=Math.sqrt(1-y*y),th=GA*i;
    P.push({r:h(i+1),k:h(i+3),q:h(i+5),cl:Math.floor(h(i+9)*7),s:[Math.cos(th)*rr,y,Math.sin(th)*rr],x:Math.cos(th)*rr,y:y,z:Math.sin(th)*rr,seen:0});}
  // target position for a particle at a stage, at time t (targets move: everything keeps flowing)
  function tgt(st,p,t){
    if(st===0){var b=1+Math.sin(t*1.1+p.k*30)*.015;return[p.s[0]*b,p.s[1]*b,p.s[2]*b]}
    if(st===1){if(p.r<.3){var a=p.k*TAU+t*.22,w=(p.q-.5)*.12;return[Math.cos(a)*(.98+w),(p.q-.5)*.06+Math.sin(a*3+t)*.02,Math.sin(a)*(.98+w)]}
      return[p.s[0]*2.8,p.s[1]*2.8+.6,p.s[2]*2.8]}
    if(st===2){var ca=p.cl/7*TAU+t*.12,c=[Math.cos(ca)*.72,Math.sin(ca*2)*.12,Math.sin(ca)*.72];
      if(p.r<.066){var u=p.k*TAU+t*.9,v=Math.acos(2*p.q-1),rad=.12;return[c[0]+rad*Math.sin(v)*Math.cos(u),c[1]+rad*Math.cos(v),c[2]+rad*Math.sin(v)*Math.sin(u)]}
      return[c[0]*.98,c[1],c[2]*.98]}
    if(st===3){if(p.r<.066){var tt=((p.r/.066)+t*.07)%1,ang=tt*14+p.k*.6,rad3=.08+(1-tt)*.72;return[Math.cos(ang)*rad3,(1-tt-.5)*.95,Math.sin(ang)*rad3]}return[0,-.6,0]}
    return[(p.k-.5)*.03,(p.q-.5)*.03,0];
  }
  function A(st,p){if(st===0)return sig(p)?1:.18+.4*p.q;if(st===1)return p.r<.3?.95:0;if(st===2)return p.r<.066?1:0;if(st===3)return p.r<.066?1:0;return 0}
  var TYPES=[{n:tr('Tender'),en:tr('TENDERS'),c:[242,9,110]},{n:tr('Hiring'),en:tr('HIRING'),c:[138,79,224]},{n:tr('Funding'),en:tr('FUNDING'),c:[255,122,180]},{n:tr('New leadership'),en:tr('LEADERSHIP'),c:[47,56,160]}];
  function sig(p){return p.r<.07}function typeOf(p){return TYPES[Math.floor(p.k*4)%4]}
  function col(st,p){if(st===0)return sig(p)?typeOf(p).c:(p.r<.3?[170,150,225]:[120,124,170]);if(st===1)return p.r<.035?[242,9,110]:[138,79,224];if(st===2)return p.cl===2?[242,9,110]:(p.cl%2?[13,18,76]:[138,79,224]);if(st===3)return[13,18,76];return[242,9,110]}
  function size(){dpr=Math.min(2,devicePixelRatio||1);W=cv.clientWidth||innerWidth;H=cv.clientHeight||innerHeight;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);mob=W<900;GUT=Math.max(24,(W-1200)/2);R=mob?Math.min(W*.3,H*.19):Math.min((W-2*GUT)*.215,H*.34);
    // on a phone the sphere sits above the headline: leave exactly its height free so they never overlap
    if(hero)hero.style.paddingTop=mob?Math.round(70+R*2.25+28)+'px':'';}
  function sm(x){x=Math.max(0,Math.min(1,x));return x*x*(3-2*x)}
  function prog(){var r=scr.getBoundingClientRect(),vh=innerHeight||H;if(field){var on=r.top<vh*.5&&r.bottom>vh*.55;if(on!==fieldOn){fieldOn=on;field.classList.toggle('lp-off',!on)}}return Math.min(4,Math.max(0,-r.top/vh))}
  var fieldOn=true;
  var mx=0,my=0,tmx=0,tmy=0;function onMove(e){tmx=e.clientX/innerWidth-.5;tmy=e.clientY/innerHeight-.5}addEventListener('pointermove',onMove);
  var flares=[],CITIES=[tr('London'),tr('Vienna'),tr('Warsaw'),'Oslo','Berlin','Bergen',tr('Zurich'),tr('Stockholm')],CNT=[318,1204,96,41];var iv=setInterval(function(){CNT[Math.random()*4|0]++},900);
  var TAG_I=[];P.forEach(function(p,i){if(p.r<.035&&TAG_I.length<40&&p.q>.5)TAG_I.push(i)});TAG_I=TAG_I.filter(function(_,i){return i%6===0});
  var burstOn=0,burstT=0,pulses=[],shock=0,last=-1,T0=performance.now(),rot=0,prevT=0,prSm=0;
  function proj(X,Y,Z,c){var x1=X*c[0]-Z*c[1],z1=X*c[1]+Z*c[0],y1=Y*c[2]-z1*c[3],z2=Y*c[3]+z1*c[2],pz=1/(1+z2*.42);return[cx+x1*R*pz,cy+y1*R*pz,z2,pz]}
  function frame(now){try{draw(now)}catch(e){if(!frame.err){frame.err=1;console.error('landing scene',e)}}if(alive)raf=requestAnimationFrame(frame)}
  function draw(now){
    var t=(now-T0)/1000,dt=Math.min(.05,t-prevT);prevT=t;
    var pr=prog();prSm+=(pr-prSm)*(1-Math.pow(.84,dt*60));
    // in sync with the text: each shape forms while its chapter scrolls in and is complete when the chapter is centred, then holds
    var xa=prSm+.55,ba=Math.floor(xa),ps=Math.max(0,Math.min(4,ba-1+Math.max(0,Math.min(1,(xa-ba)/.5))));
    var st=Math.min(3,Math.floor(ps)),fr=ps-st;if(ps>=4){st=3;fr=1}
    var act=Math.min(4,Math.round(pr));if(act!==lastAct){lastAct=act;chs.forEach(function(c,i){c.classList.toggle('lp-in',i===act)})}
    mx+=(tmx-mx)*.04;my+=(tmy-my)*.04;
    var tcx=mob?W/2:GUT+(W-2*GUT)*.75,tcy=H*.52,fade=1;
    if(mob){ // phone: the hero sphere scrolls away with the headline (never under the text), fades, and the next shape fades in at a fixed spot
      var kk=sm((pr-.4)/.5);tcy=(70+R*1.12-pr*H)*(1-kk)+H*.3*kk;
      fade=pr<.12?1:pr<.5?1-(pr-.12)/.38:pr<.85?(pr-.5)/.35:1;fade=Math.max(0,Math.min(1,fade));}
    cx=cx==null?tcx:cx+(tcx-cx)*.05;cy=mob||cy==null?tcy:cy+(tcy-cy)*.05;
    rot+=still?0:dt*(.16-.1*sm(ps-2.5));
    var rY=rot+mx*.7,rX=-.32+my*.4+.22*sm(ps-2.2),C=[Math.cos(rY),Math.sin(rY),Math.cos(rX),Math.sin(rX)];
    ctx.globalAlpha=1;ctx.clearRect(0,0,W,H);ctx.globalAlpha=fade;
    // soft halo behind the form
    var core=sm((ps-2.4)/1.4),g=ctx.createRadialGradient(cx,cy,0,cx,cy,R*1.25);
    g.addColorStop(0,'rgba(242,9,110,'+(.05+.16*core)+')');g.addColorStop(.45,'rgba(184,125,255,'+(.1+.05*core)+')');g.addColorStop(1,'rgba(247,245,252,0)');
    ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
    // stage guides: equator in 1, spokes in 2, gates in 3
    var e1=Math.max(0,1-Math.abs(ps-1)*1.6),e2=Math.max(0,1-Math.abs(ps-2)*1.6),e3=Math.max(0,1-Math.abs(ps-3)*1.4);
    function ring(rad,yy,a,lw,clr){ctx.beginPath();for(var k=0;k<=72;k++){var an=k/72*TAU,q=proj(Math.cos(an)*rad,yy,Math.sin(an)*rad,C);k?ctx.lineTo(q[0],q[1]):ctx.moveTo(q[0],q[1])}ctx.strokeStyle=clr.replace('A',a);ctx.lineWidth=lw;ctx.stroke()}
    if(ps<.9){var a0=(1-ps/.9)*.12;for(var L=-2;L<=2;L++){var yy=L*.38;ring(Math.sqrt(1-yy*yy),yy,a0,1,'rgba(13,18,76,A)')}}
    if(e1>0){ring(.98,0,.25*e1,1,'rgba(138,79,224,A)');ring(1.1,0,.12*e1,1,'rgba(13,18,76,A)')}
    if(e2>0){for(var c2=0;c2<7;c2++){var ca=c2/7*TAU+t*.12,q=proj(Math.cos(ca)*.72,Math.sin(ca*2)*.12,Math.sin(ca)*.72,C);ctx.strokeStyle='rgba(13,18,76,'+(.18*e2)+')';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(q[0],q[1]);ctx.stroke();ctx.strokeStyle='rgba(138,79,224,'+(.5*e2)+')';var s2=R*.22*q[3];ctx.strokeRect(q[0]-s2/2,q[1]-s2/2,s2,s2);if(q[2]<0.05){ctx.fillStyle='rgba(13,18,76,'+(.8*e2*q[3])+')';ctx.font='500 10px JetBrains Mono';ctx.fillText(PROG[c2],q[0]-s2/2,q[1]+(c2%2?-s2/2-8:s2/2+14))}}}
    if(e3>0){for(var k3=0;k3<7;k3++){var u3=k3/6,yy3=(u3-.5)*.95,rad=.08+u3*.72;var gl=proj(-rad,-yy3,0,C);ctx.fillStyle='rgba(13,18,76,'+(.6*e3)+')';ctx.font='500 10px JetBrains Mono';ctx.fillText('G'+(7-k3),gl[0]-26,gl[1]+3);ring(rad,-yy3,(.12+.18*Math.max(0,Math.sin(t*2.2-k3*.9)))*e3,1.2,'rgba(13,18,76,A)')}}
    // particles: each eases toward its moving target, staggered so shapes flow instead of snapping
    var moving=!still&&((fr>.02&&fr<.98)||Math.abs(pr-prSm)>.03);
    var pts=[],cons=[];
    for(var i=0;i<N;i++){var p=P[i],stg=sm((fr-p.k*.22)/.78),T1=tgt(st,p,t),T2=tgt(st+1,p,t);
      var tx=T1[0]+(T2[0]-T1[0])*stg,ty=T1[1]+(T2[1]-T1[1])*stg,tz=T1[2]+(T2[2]-T1[2])*stg,ease=still?1:1-Math.pow(1-(.11+p.q*.06),dt*60);
      p.x+=(tx-p.x)*ease;p.y+=(ty-p.y)*ease;p.z+=(tz-p.z)*ease;
      var al=A(st,p)+(A(st+1,p)-A(st,p))*stg;if(al<.02)continue;
      var q=proj(p.x,p.y,p.z,C),dep=(1-q[2])/2;
      var c1=col(st,p),c3=col(st+1,p),c=[c1[0]+(c3[0]-c1[0])*stg|0,c1[1]+(c3[1]-c1[1])*stg|0,c1[2]+(c3[2]-c1[2])*stg|0];
      var sz=(1.1+dep*2.2)*(ps>1.6&&p.r<.066?1.7:1)*(ps<.8&&sig(p)?1.9+dep:1)*(mob?.95:1);
      var aa=Math.min(1,al*(.22+dep*.85));
      // motion streak: while a point travels between shapes it leaves a short fading trail, so the change reads as flow
      if(moving&&p.px!=null){var vx=q[0]-p.px,vy=q[1]-p.py,sp=vx*vx+vy*vy;if(sp>6){var kl=Math.min(4,18/Math.sqrt(sp));
        ctx.strokeStyle='rgba('+c[0]+','+c[1]+','+c[2]+','+(aa*.35)+')';ctx.lineWidth=Math.max(1,sz*.6);ctx.beginPath();ctx.moveTo(q[0]-vx*kl,q[1]-vy*kl);ctx.lineTo(q[0],q[1]);ctx.stroke()}}
      p.px=q[0];p.py=q[1];
      ctx.fillStyle='rgba('+c[0]+','+c[1]+','+c[2]+','+aa+')';ctx.fillRect(q[0]-sz/2,q[1]-sz/2,sz,sz);
      // proof: each verified point flashes once as it locks onto the orbit
      if(st===0&&p.r<.3&&stg>.97&&!p.lk&&!still){p.lk=t}if(ps<.4)p.lk=0;
      if(p.lk&&t-p.lk<.7&&dep>.35){var lk=(t-p.lk)/.7;ctx.strokeStyle='rgba(242,9,110,'+((1-lk)*.8)+')';ctx.lineWidth=1;var lr=sz+lk*10;ctx.strokeRect(q[0]-lr/2,q[1]-lr/2,lr,lr)}
      // context: remember the points of each programme to draw its constellation
      if(ps>1.4&&ps<2.6&&p.r<.066&&dep>.25)(cons[p.cl]=cons[p.cl]||[]).push(q);
      if(ps<.7&&sig(p)&&dep>.5)pts.push([q[0],q[1],i]);
      if(ps<.8&&sig(p)&&dep>.55){ctx.strokeStyle='rgba(255,255,255,'+(.9*(1-ps/.8))+')';ctx.lineWidth=1;ctx.strokeRect(q[0]-sz/2-.5,q[1]-sz/2-.5,sz+1,sz+1)}
    }
    // context: each programme's signals join into a small constellation
    var ce=Math.max(0,1-Math.abs(ps-2)*1.6);
    if(ce>0){cons.forEach(function(arr,ci){if(!arr)return;arr.sort(function(a,b){return a[0]-b[0]});ctx.strokeStyle=(ci===2?'rgba(242,9,110,':'rgba(138,79,224,')+(.28*ce)+')';ctx.lineWidth=1;ctx.beginPath();
      for(var j=1;j<arr.length;j++){var a=arr[j-1],b2=arr[j];if(Math.abs(a[0]-b2[0])+Math.abs(a[1]-b2[1])<R*.25){ctx.moveTo(a[0],a[1]);ctx.lineTo(b2[0],b2[1])}}ctx.stroke()})}
    // the one: as everything collapses, a flash and two shock rings mark the moment it becomes one step
    if(ps>3.55&&!burstOn){burstOn=1;burstT=t}if(ps<3.3)burstOn=0;
    if(burstOn&&!still){var bt=t-burstT;if(bt<1.4){var bk=bt/1.4;
      var bg=ctx.createRadialGradient(cx,cy,0,cx,cy,R*(.3+bk*1.2));bg.addColorStop(0,'rgba(255,255,255,'+((1-bk)*.85)+')');bg.addColorStop(.4,'rgba(242,9,110,'+((1-bk)*.35)+')');bg.addColorStop(1,'rgba(242,9,110,0)');
      ctx.fillStyle=bg;ctx.fillRect(cx-R*2,cy-R*2,R*4,R*4);
      for(var sw=0;sw<2;sw++){var k4=Math.max(0,bk-sw*.15);ctx.strokeStyle='rgba(242,9,110,'+((1-k4)*.7)+')';ctx.lineWidth=2-sw;var r4=R*.1+k4*R*(1.1+sw*.4);ctx.strokeRect(cx-r4,cy-r4,r4*2,r4*2)}}}
    // the scan: a band sweeps the market, reading it; tagged signals show where they came from
    if(ps<1.2&&!mob){var sa=Math.max(0,1-ps/1.2);TAG_I=[];var sy=cy+R*Math.sin(t*.55)*1.02;
      var sg=ctx.createLinearGradient(0,sy-26,0,sy+26);sg.addColorStop(0,'rgba(242,9,110,0)');sg.addColorStop(.5,'rgba(242,9,110,'+(.10*sa)+')');sg.addColorStop(1,'rgba(242,9,110,0)');
      ctx.fillStyle=sg;ctx.fillRect(cx-R*1.15,sy-26,R*2.3,52);ctx.fillStyle='rgba(242,9,110,'+(.3*sa)+')';ctx.fillRect(cx-R*1.15,sy,R*2.3,1);
      ctx.font='500 10px JetBrains Mono';ctx.fillText(tr('READING')+' · '+(4812-Math.round((Math.sin(t*.55)+1)*600)).toLocaleString('en')+' '+tr('EVENTS'),cx+R*1.18-150,sy-8);
      var shown=0;for(var j=0;j<TAG_I.length&&shown<(mob?3:6);j++){var p2=P[TAG_I[j]],q2=proj(p2.x,p2.y,p2.z,C);if(q2[2]>-.15)continue;shown++;
        var lx=q2[0]+(q2[0]>cx?34:-34),ly=q2[1]-22,txt=TAGS[j%TAGS.length],tw=ctx.measureText(txt).width+14;
        ctx.strokeStyle='rgba(242,9,110,'+(.6*sa)+')';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(q2[0],q2[1]);ctx.lineTo(lx,ly);ctx.stroke();
        var bx=q2[0]>cx?lx:lx-tw;if(bx+tw>W-8){lx=q2[0]-34;bx=lx-tw}else if(bx<8){lx=q2[0]+34;bx=lx}ctx.fillStyle='rgba(255,255,255,'+(.92*sa)+')';ctx.fillRect(bx,ly-10,tw,18);ctx.strokeStyle='rgba(13,18,76,'+(.15*sa)+')';ctx.strokeRect(bx,ly-10,tw,18);
        ctx.fillStyle='rgba(13,18,76,'+sa+')';ctx.fillText(txt,bx+7,ly+3);ctx.fillStyle='rgba(242,9,110,'+sa+')';ctx.fillRect(q2[0]-3,q2[1]-3,6,6)}}
    // flares: a fresh signal lights up with its type and place, so the dots read as real events
    if(ps<.8&&!still&&pts.length){
      if(flares.length<(mob?2:4)&&Math.random()<.07){var f0=pts[Math.random()*pts.length|0];flares.push({i:f0[2],t:0,city:CITIES[Math.random()*CITIES.length|0]})}
      var fa=1-ps/.8;ctx.font='600 11px "Inter Tight",sans-serif';
      flares.forEach(function(f){f.t+=dt;var p3=P[f.i],q3=proj(p3.x,p3.y,p3.z,C),T3=typeOf(p3),k=Math.min(1,f.t/.25)*Math.max(0,Math.min(1,(3.2-f.t)/.5))*fa;if(k<=0)return;
        var rr=6+((f.t*1.4)%1)*22;ctx.strokeStyle='rgba('+T3.c+','+(k*(1-((f.t*1.4)%1)))+')';ctx.lineWidth=1.5;ctx.strokeRect(q3[0]-rr/2,q3[1]-rr/2,rr,rr);
        var txt=T3.n+' · '+f.city,tw=ctx.measureText(txt).width+22,lx=q3[0]+14,ly=q3[1]-26;if(lx+tw>W-8)lx=q3[0]-14-tw;lx=Math.max(8,lx);ly=Math.max(mob?64:8,ly);if(mob&&ly>cy+R*.9)ly=cy+R*.9;
        ctx.fillStyle='rgba(255,255,255,'+(.96*k)+')';ctx.fillRect(lx,ly,tw,22);ctx.fillStyle='rgba('+T3.c+','+k+')';ctx.fillRect(lx,ly,4,22);
        ctx.fillStyle='rgba(13,18,76,'+k+')';ctx.fillText(txt,lx+12,ly+15);
        ctx.strokeStyle='rgba('+T3.c+','+(.6*k)+')';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(q3[0],q3[1]);ctx.lineTo(lx<q3[0]?lx+tw:lx,ly+11);ctx.stroke()});
      flares=flares.filter(function(f){return f.t<3.2});
      // legend: what the coloured dots are
      if(!mob){var lgy=cy+R+44;ctx.font='500 10.5px "JetBrains Mono",monospace';
      var lgw=TYPES.reduce(function(w,T4,j){return w+13+ctx.measureText(T4.en+' '+CNT[j]).width+(j<TYPES.length-1?30:0)},0),xx=cx-lgw/2;   // centred under the globe
      TYPES.forEach(function(T4,j){var lab=T4.en+' '+CNT[j];ctx.fillStyle='rgba('+T4.c+','+fa+')';ctx.fillRect(xx,lgy-8,8,8);ctx.fillStyle='rgba(13,18,76,'+(.75*fa)+')';ctx.fillText(lab,xx+13,lgy);xx+=ctx.measureText(lab).width+30});}
    }
    // pink signals: a pulse travels from a lit dot into the centre, leaving a fading line
    if(ps<.8&&!still&&pts.length){
      if(pulses.length<(mob?3:6)&&Math.random()<.05){var s=pts[Math.random()*pts.length|0];pulses.push({x:s[0],y:s[1],t:0,b:(Math.random()-.5)*R*.7})}
      var fade=1-ps/.8;
      pulses.forEach(function(a){a.t+=dt*.7;var u=Math.min(1,a.t),mxp=(a.x+cx)/2+a.b,myp=(a.y+cy)/2-a.b*.35;
        ctx.beginPath();for(var k=0;k<=24;k++){var v=Math.max(0,u-.35)+(u-Math.max(0,u-.35))*k/24,qx=(1-v)*(1-v)*a.x+2*(1-v)*v*mxp+v*v*cx,qy=(1-v)*(1-v)*a.y+2*(1-v)*v*myp+v*v*cy;k?ctx.lineTo(qx,qy):ctx.moveTo(qx,qy)}
        var gr=ctx.createLinearGradient(a.x,a.y,cx,cy);gr.addColorStop(0,'rgba(242,9,110,0)');gr.addColorStop(1,'rgba(242,9,110,'+(.55*fade*(1-Math.max(0,a.t-1)*3))+')');
        ctx.strokeStyle=gr;ctx.lineWidth=1.4;ctx.stroke();
        var hx=(1-u)*(1-u)*a.x+2*(1-u)*u*mxp+u*u*cx,hy=(1-u)*(1-u)*a.y+2*(1-u)*u*myp+u*u*cy;ctx.fillStyle='rgba(242,9,110,'+fade+')';ctx.fillRect(hx-2.5,hy-2.5,5,5);
        if(a.t>=1&&!a.hit){a.hit=1;shock=Math.max(shock,.5)}});
      pulses=pulses.filter(function(a){return a.t<1.3});
    }
    // the centre reacts when signals land
    shock*=.94;if(shock>.02&&ps<.8){ctx.strokeStyle='rgba(242,9,110,'+(shock*.8)+')';ctx.lineWidth=1.5;var sr=8+(1-shock)*40;ctx.strokeRect(cx-sr/2,cy-sr/2,sr,sr)}
    // the one next step
    var oneK=sm((ps-3.25)/.65);
    if(oneK>0){var ob=oneK<1?1+Math.sin(oneK*Math.PI)*.18:1,S=R*.24*oneK*ob,ph=(t%2.6)/2.6;
      ctx.save();ctx.translate(cx,cy);ctx.rotate(still?0:Math.sin(t*.6)*.12+.785*(1-oneK));
      ctx.shadowColor='rgba(242,9,110,.55)';ctx.shadowBlur=60*oneK;ctx.fillStyle='rgba(242,9,110,'+oneK+')';ctx.fillRect(-S/2,-S/2,S,S);ctx.shadowBlur=0;
      ctx.strokeStyle='rgba(13,18,76,'+(.9*oneK)+')';ctx.lineWidth=2;ctx.strokeRect(-S/2+S*.2,-S/2-S*.2,S,S);ctx.restore();
      ctx.fillStyle='rgba(13,18,76,'+oneK+')';ctx.font='500 11px JetBrains Mono';ctx.textAlign='center';ctx.fillText(tr('1 NEXT STEP · TODAY'),cx,cy+S*.9+24);ctx.textAlign='start';
      // a few pixels keep orbiting the step: the signals it came from
      if(!still)for(var o2=0;o2<14;o2++){var oa=t*(.5+o2%3*.15)+o2*.45,orr=S*(.95+(o2%4)*.18);var ox=cx+Math.cos(oa)*orr,oy=cy+Math.sin(oa)*orr*.62;
        ctx.fillStyle=(o2%3===0?'rgba(242,9,110,':'rgba(138,79,224,')+(.7*oneK)+')';var oz=2+(o2%3);ctx.fillRect(ox-oz/2,oy-oz/2,oz,oz)}
      for(var w=0;w<2;w++){var phw=(ph+w*.5)%1;ctx.strokeStyle='rgba(242,9,110,'+((1-phw)*.45*oneK)+')';ctx.lineWidth=1;var rr=S*.7+phw*R*.9;ctx.strokeRect(cx-rr,cy-rr,rr*2,rr*2)}
    }
    var cur=Math.round(pr);dots.forEach(function(d,i){d.classList.toggle('lp-on',i===cur)});
  }
  function glow(e){var b=e.currentTarget,r=b.getBoundingClientRect();b.style.setProperty('--x',(e.clientX-r.left)+'px');b.style.setProperty('--y',(e.clientY-r.top)+'px')}
  var cards=root.querySelectorAll('.lp-b');cards.forEach(function(b){b.addEventListener('pointermove',glow)});
  addEventListener('resize',size);size();raf=requestAnimationFrame(frame);
  return function(){alive=false;cancelAnimationFrame(raf);clearInterval(iv);removeEventListener('pointermove',onMove);removeEventListener('resize',size);cards.forEach(function(b){b.removeEventListener('pointermove',glow)})};

}

export function startMark(cv: HTMLCanvasElement | null): () => void {

  if(!cv)return function(){};var ctx=cv.getContext('2d'),W,H,dpr,g=6,P=[],still=matchMedia('(prefers-reduced-motion: reduce)').matches;
  var mx=-1e4,my=-1e4,on=false,alive=true,raf=0;
  function build(){dpr=Math.min(2,devicePixelRatio||1);W=cv.clientWidth;H=cv.clientHeight;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);
    g=Math.max(5,Math.round(W/72));var S=W*.62,ox=(W-S)/2,oy=(H-S)/2-H*.03,u=S/72,T=[];
    // the viewfinder corners (navy on white is lost on navy here, so they glow purple) and the pink square in the middle
    function seg(x1,y1,x2,y2){var n=Math.max(2,Math.round(Math.hypot(x2-x1,y2-y1)*u/(g*.75)));for(var k=0;k<=n;k++)T.push([ox+(x1+(x2-x1)*k/n)*u,oy+(y1+(y2-y1)*k/n)*u,1])}
    seg(8,23,8,8);seg(8,8,23,8);seg(49,8,64,8);seg(64,8,64,23);seg(64,49,64,64);seg(64,64,49,64);seg(23,64,8,64);seg(8,64,8,49);
    for(var x=26;x<=46;x+=g/u)for(var y=26;y<=46;y+=g/u)T.push([ox+x*u,oy+y*u,0]);
    P=T.map(function(t,i){var a=Math.random()*6.283,r=W*(.5+Math.random()*.5);return{tx:t[0],ty:t[1],k:t[2],x:W/2+Math.cos(a)*r,y:H/2+Math.sin(a)*r,sx:W*(.08+Math.random()*.84),sy:H*(.06+Math.random()*.8),d:Math.random()}});
    for(var n=0;n<260;n++){var a=Math.random()*6.283,r=W*(.25+Math.random()*.4);P.push({tx:W/2+Math.cos(a)*r,ty:H/2+Math.sin(a)*r,k:2,x:Math.random()*W,y:Math.random()*H,d:Math.random()})} // noise that never joins
  }
  var T0=performance.now();
  function frame(now){var t=(now-T0)/1000,cyc=still?3:t%9,form=cyc<1.6?0:1;
    ctx.clearRect(0,0,W,H);
    for(var i=0;i<P.length;i++){var p=P[i],tx=p.tx,ty=p.ty;
      if(p.k<2&&!form){tx=p.sx+Math.sin(t*.8+p.d*30)*10;ty=p.sy+Math.cos(t*.7+p.d*30)*10}
      if(p.k===2){tx+=Math.sin(t*.7+p.d*20)*14;ty+=Math.cos(t*.6+p.d*20)*14}
      var dx=p.x-mx,dy=p.y-my,dd=Math.sqrt(dx*dx+dy*dy);if(dd<70){tx+=dx/dd*(70-dd)*.9;ty+=dy/dd*(70-dd)*.9}
      var e=still?1:(.07+p.d*.06);p.x+=(tx-p.x)*e;p.y+=(ty-p.y)*e;
      var sh=form&&p.k===0?.88+.12*Math.sin(t*3-(p.tx+p.ty)*.03):1;
      ctx.fillStyle=p.k===0?'rgba(242,9,110,'+sh+')':p.k===1?'rgba(255,255,255,.95)':'rgba(158,162,214,.35)';
      var z=p.k===2?1.6:Math.max(2.6,g*.62);ctx.fillRect(p.x-z/2,p.y-z/2,z,z)}
    if(on&&alive)raf=requestAnimationFrame(frame)}
  function mv(e){var r=cv.getBoundingClientRect();mx=e.clientX-r.left;my=e.clientY-r.top}function lv(){mx=my=-1e4}
  cv.addEventListener('pointermove',mv);cv.addEventListener('pointerleave',lv);
  var io=new IntersectionObserver(function(es){var v=es[0].isIntersecting;if(v&&!on){on=true;raf=requestAnimationFrame(frame)}on=v});io.observe(cv);
  addEventListener('resize',build);build();
  return function(){alive=false;cancelAnimationFrame(raf);io.disconnect();removeEventListener('resize',build);cv.removeEventListener('pointermove',mv);cv.removeEventListener('pointerleave',lv)};

}
