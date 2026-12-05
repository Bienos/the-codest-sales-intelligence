// @ts-nocheck
/* The two canvases on the landing page (pages/Landing.tsx), and the scroll choreography around them.
   startScene: one funnel told in five shapes, the same points throughout. A slowly turning sphere of market signals (4 812);
   as the page scrolls the unproven ones fall away and the quoted ones settle into an orbit (proof, 1 403); they gather into
   seven programmes, each a knot of different signal types (context, 212); they stream down through the seven gates G1 to G7,
   most stopped on the way (selection, 64); and what passes becomes the Revenue Intelligence mark, one pink square in a
   viewfinder (the next step). The text beside each shape reveals with the scroll and its number counts down from the last one.
   It also reveals the feature cards below as they come into view.
   startMark: The Codest logo at the end of the page, with signals drifting in and fading into it.
   Both return a cleanup function; all numbers and names they draw are examples. */
import { tr } from "../locale";

export function startScene(root: HTMLElement): () => void {

  var cv=root.querySelector('#lp-cv'),ctx=cv.getContext('2d'),scr=root.querySelector('#lp-scrolly'),prog=root.querySelector('#lp-prog'),dots=root.querySelectorAll('#lp-prog i');var raf=0,alive=true,field=root.querySelector('.lp-field'),hero=root.querySelector('.lp-hero'),lastAct=-1,chs=[].slice.call(root.querySelectorAll('.lp-chapters > .lp-ch'));
  var still=matchMedia('(prefers-reduced-motion: reduce)').matches,mob=innerWidth<900;
  root.classList.add('lp-js');
  var N=mob?1500:3000,P=[],W,H,dpr,R,GUT=24,cx=null,cy=null;
  function h(n){var x=Math.sin(n*12.9898+78.233)*43758.5453;return x-Math.floor(x)}
  var GA=Math.PI*(3-Math.sqrt(5)),TAU=6.2832;
  var PROG=['BANK AG · CORE','PAY AS · MIGRATION','INSURANCE · CLOUD','FINTECH · HIRING','AGENCY · TENDER','BANK SA · DATA','LEASING · RENEWAL'];
  var TAGS=['TENDER · LONDON','NEWSROOM · VIENNA','JOB ADS · WARSAW','REGULATOR · OSLO','TRADE NEWS · BERLIN','FUNDING · BERGEN'];
  // proof: what a quote at the source looks like (examples)
  var QUOTES=[[tr('“…has selected a new core banking platform…”'),'NEWSROOM · '+tr('Vienna').toUpperCase()],[tr('“…we are hiring 12 Java engineers…”'),tr('JOB ADS')+' · '+tr('Warsaw').toUpperCase()],
    [tr('“…appoints a new Chief Technology Officer…”'),'TRADE NEWS · OSLO'],[tr('“…invites tenders for a data platform…”'),tr('TENDER')+' · '+tr('London').toUpperCase()]];
  // selection: the seven gates every opportunity is checked against, as in the app
  var GATES=[tr('ACCOUNT'),tr('INITIATIVE'),tr('ENGINEERING'),tr('DEMAND'),tr('ACCESS'),tr('BUYER'),tr('DELIVERY')];
  for(var i=0;i<N;i++){var y=1-(i/(N-1))*2,rr=Math.sqrt(1-y*y),th=GA*i;
    P.push({r:h(i+1),k:h(i+3),q:h(i+5),cl:Math.floor(h(i+9)*7),s:[Math.cos(th)*rr,y,Math.sin(th)*rr],x:Math.cos(th)*rr,y:y,z:Math.sin(th)*rr,seen:0});}
  // the funnel of stage 3: where a point is on its way down through the gates at time t. Two in three are stopped at one of the
  // seven gates and thrown out sideways; the rest pass all seven, turn pink and gather in the spout under the funnel.
  // returns [x, y, z, alpha, state (0 flowing, 1 stopped, 2 passed), gate]
  function funY(u){return -.66+u*1.18}function funR(u){return .9-.78*u}
  function fun(p,t){var u=((p.r/.066)+t*.05)%1,fg=p.q<.33?8:1+Math.floor((p.q-.33)/.67*7),ug=fg/8,sp=p.k*TAU+t*.15;
    if(u<ug){var uu=Math.min(u,.9),rad=funR(uu),yy=funY(uu);if(u>.9){var e=(u-.9)/.1;rad*=1-e*.9;yy+=e*.2}var a=sp+u*9;
      return[Math.cos(a)*rad,yy,Math.sin(a)*rad,Math.min(1,u/.06)*(u>.96?(1-u)/.04:1),fg>7&&u>.875?2:0,fg]}
    var d=u-ug,a2=sp+ug*9,ra=funR(ug)+d*4.2;return[Math.cos(a2)*ra,funY(ug)+d*.7,Math.sin(a2)*ra,Math.max(0,1-d/.12),1,fg]}
  // target position for a particle at a stage, at time t (targets move: everything keeps flowing)
  function tgt(st,p,t){
    if(st===0){var b=1+Math.sin(t*1.1+p.k*30)*.015;return[p.s[0]*b,p.s[1]*b,p.s[2]*b]}
    // proof: the quoted ones settle into an orbit; the rest fall away below, like dust
    if(st===1){if(p.r<.3){var a=p.k*TAU+t*.22,w=(p.q-.5)*.14+(p.r<.12?-.06:0);return[Math.cos(a)*(.98+w),(p.q-.5)*.05+Math.sin(a*3+t)*.02,Math.sin(a)*(.98+w)]}
      return[p.s[0]*1.3,1.9+p.s[1]*.5,p.s[2]*1.3]}
    // context: seven knots on one ring, each a small sphere of different signals about one company
    if(st===2){var ca=p.cl/7*TAU+t*.07,c=[Math.cos(ca)*.82,0,Math.sin(ca)*.82];
      if(p.r<.066){var u=p.k*TAU+t*.6,v=Math.acos(2*p.q-1),rad=p.cl===0?.13:.1;return[c[0]+rad*Math.sin(v)*Math.cos(u),c[1]+rad*Math.cos(v),c[2]+rad*Math.sin(v)*Math.sin(u)]}
      return c}
    if(st===3){if(p.r<.066&&p._f)return p._f;return[0,funY(0),0]}
    return[(p.k-.5)*.03,(p.q-.5)*.03,0];
  }
  function A(st,p){if(st===0)return sig(p)?1:.18+.4*p.q;if(st===1)return p.r<.3?.95:0;if(st===2)return p.r<.066?1:0;if(st===3)return p.r<.066&&p._f?p._f[3]:0;return 0}
  var TYPES=[{n:tr('Tender'),en:tr('TENDERS'),c:[242,9,110]},{n:tr('Hiring'),en:tr('HIRING'),c:[138,79,224]},{n:tr('Funding'),en:tr('FUNDING'),c:[255,122,180]},{n:tr('New leadership'),en:tr('LEADERSHIP'),c:[47,56,160]}];
  function sig(p){return p.r<.07}function typeOf(p){return TYPES[Math.floor(p.k*4)%4]}
  function col(st,p){if(st===0)return sig(p)?typeOf(p).c:(p.r<.3?[170,150,225]:[120,124,170]);if(st===1)return p.r<.035?[242,9,110]:[138,79,224];if(st===2)return typeOf(p).c;
    if(st===3)return !p._f||p.r>=.066?[13,18,76]:p._f[4]===2?[242,9,110]:p._f[4]===1?[150,154,206]:[13,18,76];return[242,9,110]}
  function size(){dpr=Math.min(2,devicePixelRatio||1);W=cv.clientWidth||innerWidth;H=cv.clientHeight||innerHeight;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);mob=W<900;GUT=Math.max(24,(W-1200)/2);R=mob?Math.min(W*.3,H*.19):Math.min((W-2*GUT)*.215,H*.34);
    // on a phone the sphere sits above the headline: leave exactly its height free so they never overlap
    if(hero)hero.style.paddingTop=mob?Math.round(70+R*2.25+28)+'px':'';}
  function sm(x){x=Math.max(0,Math.min(1,x));return x*x*(3-2*x)}
  function progress(){var r=scr.getBoundingClientRect(),vh=innerHeight||H;if(field){var on=r.top<vh*.5&&r.bottom>vh*.55;if(on!==fieldOn){fieldOn=on;field.classList.toggle('lp-off',!on);if(prog)prog.classList.toggle('lp-off',!on)}}return Math.min(4,Math.max(0,-r.top/vh))}
  var fieldOn=true;
  var mx=0,my=0,tmx=0,tmy=0;function onMove(e){tmx=e.clientX/innerWidth-.5;tmy=e.clientY/innerHeight-.5}addEventListener('pointermove',onMove);
  var flares=[],CITIES=[tr('London'),tr('Vienna'),tr('Warsaw'),'Oslo','Berlin','Bergen',tr('Zurich'),tr('Stockholm')],CNT=[318,1204,96,41];var iv=setInterval(function(){CNT[Math.random()*4|0]++},900);
  var TAG_I=[];P.forEach(function(p,i){if(p.r<.035&&TAG_I.length<40&&p.q>.5)TAG_I.push(i)});TAG_I=TAG_I.filter(function(_,i){return i%6===0});
  // the ring points that can carry a quote
  var QI=[];P.forEach(function(p,i){if(p.r<.3&&p.r>.2&&Math.abs(p.q-.5)<.2&&QI.length<48)QI.push(i)});var qslots=[];
  var burstOn=0,burstT=0,pulses=[],shock=0,T0=performance.now(),rot=0,prevT=0,prSm=0,gHit=[0,0,0,0,0,0,0];

  // the text beside the shapes: each chapter rises into place as it nears the middle of the screen, and its number counts down
  // from the one before (4 812 signals, 1 403 with a quote, 212 programmes, 64 that pass every gate)
  var vs=chs.map(function(){return -1}),NUMS=[4812,1403,212,64],count=null;
  var statEls=chs.map(function(c){return c.querySelector('.lp-stat b')});
  function fmt(n){return String(n).replace(/\B(?=(\d{3})+(?!\d))/g,' ')}
  function chapters(now){var vh=innerHeight||H;
    chs.forEach(function(c,i){if(!i)return;var r=c.getBoundingClientRect(),d=Math.abs(r.top+r.height/2-vh/2)/(vh*.62),v=still?1:Math.round(sm(1-d)*100)/100;
      if(v!==vs[i]){vs[i]=v;c.style.setProperty('--v',v)}});
    if(count){var k=Math.min(1,(now-count.t0)/1300),e=1-Math.pow(1-k,3);count.el.textContent=fmt(Math.round(count.from+(count.to-count.from)*e));if(k>=1)count=null}}

  function proj(X,Y,Z,c){var x1=X*c[0]-Z*c[1],z1=X*c[1]+Z*c[0],y1=Y*c[2]-z1*c[3],z2=Y*c[3]+z1*c[2],pz=1/(1+z2*.42);return[cx+x1*R*pz,cy+y1*R*pz,z2,pz]}
  function rrect(x,y,w,hh,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+hh,r);ctx.arcTo(x+w,y+hh,x,y+hh,r);ctx.arcTo(x,y+hh,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath()}
  // viewfinder corners, the motif of the Revenue Intelligence mark
  function corners(x,y,s,arm,lw,clr){ctx.strokeStyle=clr;ctx.lineWidth=lw;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();
    [[-1,-1],[1,-1],[1,1],[-1,1]].forEach(function(d){var X=x+d[0]*s,Y=y+d[1]*s;ctx.moveTo(X,Y-d[1]*arm);ctx.lineTo(X,Y);ctx.lineTo(X-d[0]*arm,Y)});ctx.stroke();ctx.lineCap='butt'}
  function pill(txt,x,y,a,clr,mono){ctx.font=mono?'500 10px "JetBrains Mono",monospace':'600 11px "Inter Tight",sans-serif';var tw=ctx.measureText(txt).width+16;
    var bx=Math.max(8,Math.min(W-8-tw,x-tw/2));ctx.fillStyle='rgba(255,255,255,'+(.94*a)+')';rrect(bx,y-11,tw,22,6);ctx.fill();ctx.strokeStyle=clr.replace('A',.45*a);ctx.lineWidth=1;ctx.stroke();
    ctx.fillStyle='rgba(13,18,76,'+a+')';ctx.fillText(txt,bx+8,y+3.5);return[bx,y-11,tw,22]}
  function overlaps(b,list){for(var j=0;j<list.length;j++){var o=list[j];if(b[0]<o[0]+o[2]+6&&o[0]<b[0]+b[2]+6&&b[1]<o[1]+o[3]+4&&o[1]<b[1]+b[3]+4)return true}return false}

  function frame(now){try{draw(now);chapters(now)}catch(e){if(!frame.err){frame.err=1;console.error('landing scene',e)}}if(alive)raf=requestAnimationFrame(frame)}
  function draw(now){
    var t=(now-T0)/1000,dt=Math.min(.05,t-prevT);prevT=t;
    var pr=progress();prSm+=(pr-prSm)*(1-Math.pow(.84,dt*60));
    if(!fieldOn&&lastAct>=0)return;      // off screen: nothing to draw
    // in sync with the text: each shape forms while its chapter scrolls in and is complete when the chapter is centred, then holds
    var xa=prSm+.55,ba=Math.floor(xa),ps=Math.max(0,Math.min(4,ba-1+Math.max(0,Math.min(1,(xa-ba)/.5))));
    var st=Math.min(3,Math.floor(ps)),fr=ps-st;if(ps>=4){st=3;fr=1}
    var act=Math.min(4,Math.round(pr));if(act!==lastAct){
      if(act>lastAct&&act>=1&&act<=3&&statEls[act]&&lastAct>=0&&!still)count={el:statEls[act],from:NUMS[act-1],to:NUMS[act],t0:now};
      lastAct=act;chs.forEach(function(c,i){c.classList.toggle('lp-in',i===act)});dots.forEach(function(d,i){d.classList.toggle('lp-on',i===act)})}
    mx+=(tmx-mx)*.04;my+=(tmy-my)*.04;
    var tcx=mob?W/2:GUT+(W-2*GUT)*.75,tcy=H*.52,fade=1;
    if(mob){ // phone: the hero sphere scrolls away with the headline (never under the text), fades, and the next shape fades in at a fixed spot
      var kk=sm((pr-.4)/.5);tcy=(70+R*1.12-pr*H)*(1-kk)+H*.3*kk;
      fade=pr<.12?1:pr<.5?1-(pr-.12)/.38:pr<.85?(pr-.5)/.35:1;fade=Math.max(0,Math.min(1,fade));}
    cx=cx==null?tcx:cx+(tcx-cx)*.05;cy=mob||cy==null?tcy:cy+(tcy-cy)*.05;
    rot+=still?0:dt*(.16-.12*sm(ps-2.5));
    var tilt=Math.max(0,1-Math.abs(ps-2)*1.4),rY=rot+mx*.7,rX=-.32+my*.4-.3*sm(tilt)+.12*sm(ps-2.2),C=[Math.cos(rY),Math.sin(rY),Math.cos(rX),Math.sin(rX)];
    ctx.globalAlpha=1;ctx.clearRect(0,0,W,H);ctx.globalAlpha=fade;
    // soft halo behind the form
    var core=sm((ps-2.4)/1.4),g=ctx.createRadialGradient(cx,cy,0,cx,cy,R*1.25);
    g.addColorStop(0,'rgba(242,9,110,'+(.05+.14*core)+')');g.addColorStop(.45,'rgba(184,125,255,'+(.1+.05*core)+')');g.addColorStop(1,'rgba(247,245,252,0)');
    ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
    // stage guides: latitudes in 0, orbit in 1, the programmes' ring in 2, gates in 3
    var e1=Math.max(0,1-Math.abs(ps-1)*1.6),e2=Math.max(0,1-Math.abs(ps-2)*1.6),e3=Math.max(0,1-Math.abs(ps-3)*1.4);
    function ring(rad,yy,a,lw,clr){ctx.beginPath();for(var k=0;k<=72;k++){var an=k/72*TAU,q=proj(Math.cos(an)*rad,yy,Math.sin(an)*rad,C);k?ctx.lineTo(q[0],q[1]):ctx.moveTo(q[0],q[1])}ctx.strokeStyle=clr.replace('A',a);ctx.lineWidth=lw;ctx.stroke()}
    if(ps<.9){var a0=(1-ps/.9)*.12;for(var L=-2;L<=2;L++){var yy=L*.38;ring(Math.sqrt(1-yy*yy),yy,a0,1,'rgba(13,18,76,A)')}}
    if(e1>0){ring(.98,0,.22*e1,1,'rgba(138,79,224,A)');ring(1.14,0,.1*e1,1,'rgba(13,18,76,A)');ring(.84,0,.07*e1,1,'rgba(242,9,110,A)')}
    if(e2>0)ring(.82,0,.14*e2,1,'rgba(13,18,76,A)');
    if(e3>0)for(var g3=1;g3<=7;g3++){var u3=g3/8;gHit[g3-1]*=.9;ring(funR(u3),funY(u3),(.1+Math.min(.4,gHit[g3-1]*.12))*e3,1.2,g3===7?'rgba(242,9,110,A)':'rgba(13,18,76,A)')}
    // particles: each eases toward its moving target, staggered so shapes flow instead of snapping
    var moving=!still&&((fr>.02&&fr<.98)||Math.abs(pr-prSm)>.03),needF=ps>1.9;
    var pts=[],cons=[];
    for(var i=0;i<N;i++){var p=P[i];if(needF&&p.r<.066)p._f=fun(p,t);
      var stg=sm((fr-p.k*.22)/.78),T1=tgt(st,p,t),T2=tgt(st+1,p,t);
      var tx=T1[0]+(T2[0]-T1[0])*stg,ty=T1[1]+(T2[1]-T1[1])*stg,tz=T1[2]+(T2[2]-T1[2])*stg,ease=still?1:1-Math.pow(1-(.11+p.q*.06),dt*60);
      p.x+=(tx-p.x)*ease;p.y+=(ty-p.y)*ease;p.z+=(tz-p.z)*ease;
      var al=A(st,p)+(A(st+1,p)-A(st,p))*stg;if(al<.02){p.px=null;continue}
      var q=proj(p.x,p.y,p.z,C),dep=(1-q[2])/2;
      var c1=col(st,p),c3=col(st+1,p),c=[c1[0]+(c3[0]-c1[0])*stg|0,c1[1]+(c3[1]-c1[1])*stg|0,c1[2]+(c3[2]-c1[2])*stg|0];
      var sz=(1.1+dep*2.2)*(ps>1.6&&p.r<.066?1.7:1)*(ps<.8&&sig(p)?1.9+dep:1)*(ps>2.6&&p._f&&p._f[4]===2?1.25:1)*(mob?.95:1);
      var aa=Math.min(1,al*(.22+dep*.85));
      // motion streak: while a point travels between shapes it leaves a short fading trail, so the change reads as flow
      if(moving&&p.px!=null){var vx=q[0]-p.px,vy=q[1]-p.py,sp=vx*vx+vy*vy;if(sp>6){var kl=Math.min(4,18/Math.sqrt(sp));
        ctx.strokeStyle='rgba('+c[0]+','+c[1]+','+c[2]+','+(aa*.35)+')';ctx.lineWidth=Math.max(1,sz*.6);ctx.beginPath();ctx.moveTo(q[0]-vx*kl,q[1]-vy*kl);ctx.lineTo(q[0],q[1]);ctx.stroke()}}
      p.px=q[0];p.py=q[1];
      ctx.fillStyle='rgba('+c[0]+','+c[1]+','+c[2]+','+aa+')';ctx.fillRect(q[0]-sz/2,q[1]-sz/2,sz,sz);
      // proof: each verified point flashes once as it locks onto the orbit
      if(st===0&&p.r<.3&&stg>.97&&!p.lk&&!still){p.lk=t}if(ps<.4)p.lk=0;
      if(p.lk&&t-p.lk<.7&&dep>.35){var lk=(t-p.lk)/.7;ctx.strokeStyle='rgba(242,9,110,'+((1-lk)*.8)+')';ctx.lineWidth=1;var lr=sz+lk*10;ctx.strokeRect(q[0]-lr/2,q[1]-lr/2,lr,lr)}
      // context: remember the points of each programme to draw its knot
      if(ps>1.4&&ps<2.6&&p.r<.066)(cons[p.cl]=cons[p.cl]||[]).push(q);
      // selection: a gate lights up as it stops a point
      if(ps>2.5&&p._f&&p._f[4]===1&&p._f[3]>.85)gHit[p._f[5]-1]+=.25;
      if(ps<.7&&sig(p)&&dep>.5)pts.push([q[0],q[1],i]);
      if(ps<.8&&sig(p)&&dep>.55){ctx.strokeStyle='rgba(255,255,255,'+(.9*(1-ps/.8))+')';ctx.lineWidth=1;ctx.strokeRect(q[0]-sz/2-.5,q[1]-sz/2-.5,sz+1,sz+1)}
    }

    // proof: a few points on the orbit show the sentence they were quoted from, word for word
    if(e1>.3&&!still){var qa=sm((e1-.3)/.5),nq=mob?1:2;
      for(var j=0;j<nq;j++){var sl=qslots[j];
        if(!sl||t-sl.t0>4.2){var best=-1;for(var tries=0;tries<12;tries++){var ci=QI[(Math.random()*QI.length)|0],pp=P[ci],qq=proj(pp.x,pp.y,pp.z,C);
            if(qq[2]<-.2&&(j===0?qq[0]<cx:qq[0]>=cx)){best=ci;break}}
          qslots[j]=sl={i:best,t0:best<0?t-3.7:t-(sl?0:j*1.6),n:((sl?sl.n:j)+2)%QUOTES.length};}
        if(sl.i<0)continue;var pq=P[sl.i],q4=proj(pq.x,pq.y,pq.z,C),life=t-sl.t0,k4=Math.min(1,life/.4)*Math.max(0,Math.min(1,(4.2-life)/.5))*qa*Math.min(1,Math.max(0,(-q4[2]+.1)/.2));if(k4<=0)continue;
        var QT=QUOTES[sl.n];ctx.font='italic 17px "Instrument Serif",Georgia,serif';var w1=ctx.measureText(QT[0]).width;ctx.font='500 9.5px "JetBrains Mono",monospace';var w2=ctx.measureText('✓ '+QT[1]).width;
        var tw=Math.max(w1,w2)+28,th=50,up=q4[1]<cy,lx=q4[0]+(q4[0]<cx?-tw-18:18),ly=q4[1]+(up?-th-22:22);
        var minX=mob?8:GUT+(W-2*GUT)*.5;lx=Math.max(minX,Math.min(W-(mob?8:56)-tw,lx));ly=Math.max(mob?64:84,Math.min(H-th-12,ly));
        ctx.strokeStyle='rgba(242,9,110,'+(.55*k4)+')';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(q4[0],q4[1]);ctx.lineTo(lx+(q4[0]<lx+tw/2?0:tw),ly+th/2);ctx.stroke();
        ctx.fillStyle='rgba(242,9,110,'+k4+')';ctx.fillRect(q4[0]-3,q4[1]-3,6,6);
        ctx.save();ctx.shadowColor='rgba(13,18,76,'+(.12*k4)+')';ctx.shadowBlur=24;ctx.shadowOffsetY=8;ctx.fillStyle='rgba(255,255,255,'+(.97*k4)+')';rrect(lx,ly,tw,th,10);ctx.fill();ctx.restore();
        ctx.fillStyle='rgba(242,9,110,'+k4+')';ctx.fillRect(lx,ly+10,3,th-20);
        ctx.fillStyle='rgba(13,18,76,'+k4+')';ctx.font='italic 17px "Instrument Serif",Georgia,serif';ctx.fillText(QT[0],lx+14,ly+22);
        ctx.font='500 9.5px "JetBrains Mono",monospace';ctx.fillStyle='rgba(242,9,110,'+k4+')';ctx.fillText('✓',lx+14,ly+39);ctx.fillStyle='rgba(132,135,174,'+k4+')';ctx.fillText(QT[1],lx+14+ctx.measureText('✓ ').width,ly+39);}}

    // context: each programme is a knot; its signals are tied to its centre, it sits in a viewfinder and carries its name
    if(e2>0&&cons.length){var ke=sm((e2-.15)/.6),cl=[];
      for(var c2=0;c2<7;c2++){var ca=c2/7*TAU+t*.07,qc=proj(Math.cos(ca)*.82,0,Math.sin(ca)*.82,C);cl.push([c2,qc])}
      cl.sort(function(a,b){return b[1][2]-a[1][2]});var boxes=[];
      cl.forEach(function(e){var ci=e[0],qc=e[1],arr=cons[ci]||[],dep=(1-qc[2])/2,hot=ci===0,a=ke*(.3+.7*dep);
        ctx.strokeStyle=(hot?'rgba(242,9,110,':'rgba(138,79,224,')+(.2*a)+')';ctx.lineWidth=1;ctx.beginPath();arr.forEach(function(q){ctx.moveTo(qc[0],qc[1]);ctx.lineTo(q[0],q[1])});ctx.stroke();
        var s=R*(hot?.18:.14)*qc[3];e.push(s,a,hot);corners(qc[0],qc[1],s,s*.42,hot?2:1.5,(hot?'rgba(242,9,110,':'rgba(13,18,76,')+(.75*a)+')')});
      ctx.font='500 10px "JetBrains Mono",monospace';
      cl.slice().reverse().forEach(function(e){var ci=e[0],qc=e[1],s=e[2],a=e[3],hot=e[4];if(qc[2]>.3&&!hot)return;
        var lab=PROG[ci]+(hot?' · 3 '+tr('SIGNALS'):''),tw=ctx.measureText(lab).width+16,b=[qc[0]-tw/2,qc[1]+s+8,tw,22],own=[qc[0]-s,qc[1]-s,2*s,2*s];
        var others=cl.filter(function(o){return o!==e}).map(function(o){return[o[1][0]-o[2],o[1][1]-o[2],2*o[2],2*o[2]]});
        if(!overlaps(b,boxes)&&!overlaps(b,others)){boxes.push(b,own);pill(lab,qc[0],qc[1]+s+19,a,hot?'rgba(242,9,110,A)':'rgba(13,18,76,A)',true)}})}

    // selection: the seven gates, named, and the pool of what got through
    if(e3>0){var ke3=sm((e3-.1)/.6);ctx.textAlign='right';ctx.font='500 10px "JetBrains Mono",monospace';
      for(var k3=1;k3<=7;k3++){var u5=k3/8,qg=proj(0,funY(u5),0,C),lx3=qg[0]-funR(u5)*R*qg[3]-14,lit=Math.min(1,gHit[k3-1]*.2);
        ctx.fillStyle='rgba(13,18,76,'+(.5+.5*lit)*ke3+')';ctx.fillText(mob?'G'+k3:'G'+k3+' · '+GATES[k3-1],lx3,qg[1]+3.5);
        ctx.fillStyle='rgba(242,9,110,'+(lit*ke3)+')';ctx.fillRect(lx3+5,qg[1]-2,4,4)}
      ctx.textAlign='start';var qs=proj(0,funY(.9)+.2,0,C),pg=ctx.createRadialGradient(qs[0],qs[1],0,qs[0],qs[1],R*.22);
      pg.addColorStop(0,'rgba(242,9,110,'+(.35*ke3)+')');pg.addColorStop(1,'rgba(242,9,110,0)');ctx.fillStyle=pg;ctx.fillRect(qs[0]-R*.3,qs[1]-R*.3,R*.6,R*.6);
      if(ps<3.4){ctx.font='500 10px "JetBrains Mono",monospace';ctx.textAlign='center';ctx.fillStyle='rgba(242,9,110,'+(ke3*sm((3.4-ps)/.3))+')';ctx.fillText(tr('PASSED ALL SEVEN'),qs[0],qs[1]+R*.2+14);ctx.textAlign='start'}}

    // the one: as everything collapses, a flash and two shock rings mark the moment it becomes one step
    if(ps>3.55&&!burstOn){burstOn=1;burstT=t}if(ps<3.3)burstOn=0;
    if(burstOn&&!still){var bt=t-burstT;if(bt<1.4){var bk=bt/1.4;
      var bg=ctx.createRadialGradient(cx,cy,0,cx,cy,R*(.3+bk*1.2));bg.addColorStop(0,'rgba(255,255,255,'+((1-bk)*.85)+')');bg.addColorStop(.4,'rgba(242,9,110,'+((1-bk)*.35)+')');bg.addColorStop(1,'rgba(242,9,110,0)');
      ctx.fillStyle=bg;ctx.fillRect(cx-R*2,cy-R*2,R*4,R*4);
      for(var sw=0;sw<2;sw++){var k6=Math.max(0,bk-sw*.15),r6=R*.1+k6*R*(1.1+sw*.4);ctx.strokeStyle='rgba(242,9,110,'+((1-k6)*.6)+')';ctx.lineWidth=2-sw;rrect(cx-r6,cy-r6,r6*2,r6*2,r6*.25);ctx.stroke()}}}
    // the scan: a band sweeps the market, reading it; tagged signals show where they came from
    var sa=Math.max(0,1-ps/.5);
    if(sa>0&&!mob){var sy=cy+R*Math.sin(t*.55)*1.02;
      var sg=ctx.createLinearGradient(0,sy-26,0,sy+26);sg.addColorStop(0,'rgba(242,9,110,0)');sg.addColorStop(.5,'rgba(242,9,110,'+(.10*sa)+')');sg.addColorStop(1,'rgba(242,9,110,0)');
      ctx.fillStyle=sg;ctx.fillRect(cx-R*1.15,sy-26,R*2.3,52);ctx.fillStyle='rgba(242,9,110,'+(.3*sa)+')';ctx.fillRect(cx-R*1.15,sy,R*2.3,1);
      ctx.font='500 10px JetBrains Mono';ctx.textAlign='right';ctx.fillText(tr('READING')+' · '+(4812-Math.round((Math.sin(t*.55)+1)*600)).toLocaleString('en')+' '+tr('EVENTS'),cx+R*1.15,sy-8);ctx.textAlign='start';
      var shown=0,tb=[];for(var j=0;j<TAG_I.length&&shown<6;j++){var p2=P[TAG_I[j]],q2=proj(p2.x,p2.y,p2.z,C);if(q2[2]>-.15)continue;shown++;
        var lx=q2[0]+(q2[0]>cx?34:-34),ly=q2[1]-22,txt=TAGS[j%TAGS.length],tw=ctx.measureText(txt).width+14;
        ctx.strokeStyle='rgba(242,9,110,'+(.6*sa)+')';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(q2[0],q2[1]);ctx.lineTo(lx,ly);ctx.stroke();
        var bx=q2[0]>cx?lx:lx-tw;if(bx+tw>W-8){lx=q2[0]-34;bx=lx-tw}else if(bx<8){lx=q2[0]+34;bx=lx}if(overlaps([bx,ly-10,tw,18],tb))continue;tb.push([bx,ly-10,tw,18]);ctx.fillStyle='rgba(255,255,255,'+(.92*sa)+')';ctx.fillRect(bx,ly-10,tw,18);ctx.strokeStyle='rgba(13,18,76,'+(.15*sa)+')';ctx.strokeRect(bx,ly-10,tw,18);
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
    }
    // legend: what the coloured dots are
    var la=Math.max(0,1-ps/.45);
    if(la>0&&!mob){var lgy=cy+R+44;ctx.font='500 10.5px "JetBrains Mono",monospace';
      var lgw=TYPES.reduce(function(w,T4,j){return w+13+ctx.measureText(T4.en+' '+CNT[j]).width+(j<TYPES.length-1?30:0)},0),xx=cx-lgw/2;   // centred under the globe
      TYPES.forEach(function(T4,j){var lab=T4.en+' '+CNT[j];ctx.fillStyle='rgba('+T4.c+','+la+')';ctx.fillRect(xx,lgy-8,8,8);ctx.fillStyle='rgba(13,18,76,'+(.75*la)+')';ctx.fillText(lab,xx+13,lgy);xx+=ctx.measureText(lab).width+30});}
    // pink signals: a pulse travels from a lit dot into the centre, leaving a fading line
    if(ps<.8&&!still&&pts.length){
      if(pulses.length<(mob?3:6)&&Math.random()<.05){var s=pts[Math.random()*pts.length|0];pulses.push({x:s[0],y:s[1],t:0,b:(Math.random()-.5)*R*.7})}
      var pf=1-ps/.8;
      pulses.forEach(function(a){a.t+=dt*.7;var u=Math.min(1,a.t),mxp=(a.x+cx)/2+a.b,myp=(a.y+cy)/2-a.b*.35;
        ctx.beginPath();for(var k=0;k<=24;k++){var v=Math.max(0,u-.35)+(u-Math.max(0,u-.35))*k/24,qx=(1-v)*(1-v)*a.x+2*(1-v)*v*mxp+v*v*cx,qy=(1-v)*(1-v)*a.y+2*(1-v)*v*myp+v*v*cy;k?ctx.lineTo(qx,qy):ctx.moveTo(qx,qy)}
        var gr=ctx.createLinearGradient(a.x,a.y,cx,cy);gr.addColorStop(0,'rgba(242,9,110,0)');gr.addColorStop(1,'rgba(242,9,110,'+(.55*pf*(1-Math.max(0,a.t-1)*3))+')');
        ctx.strokeStyle=gr;ctx.lineWidth=1.4;ctx.stroke();
        var hx=(1-u)*(1-u)*a.x+2*(1-u)*u*mxp+u*u*cx,hy=(1-u)*(1-u)*a.y+2*(1-u)*u*myp+u*u*cy;ctx.fillStyle='rgba(242,9,110,'+pf+')';ctx.fillRect(hx-2.5,hy-2.5,5,5);
        if(a.t>=1&&!a.hit){a.hit=1;shock=Math.max(shock,.5)}});
      pulses=pulses.filter(function(a){return a.t<1.3});
    }
    // the centre reacts when signals land
    shock*=.94;if(shock>.02&&ps<.8){ctx.strokeStyle='rgba(242,9,110,'+(shock*.8)+')';ctx.lineWidth=1.5;var sr=8+(1-shock)*40;ctx.strokeRect(cx-sr/2,cy-sr/2,sr,sr)}
    // the one next step: the Revenue Intelligence mark, a pink square that the viewfinder's corners close in on
    var oneK=sm((ps-3.25)/.65);
    if(oneK>0){var ob=oneK<1?1+Math.sin(oneK*Math.PI)*.18:1,S=R*.26*oneK*ob,un=S/20,ph=(t%2.8)/2.8;
      for(var w=0;w<2;w++){var phw=(ph+w*.5)%1,r7=S*.7+phw*R*.75;ctx.strokeStyle='rgba(242,9,110,'+((1-phw)*(1-phw)*.35*oneK)+')';ctx.lineWidth=1;rrect(cx-r7,cy-r7,r7*2,r7*2,r7*.22);ctx.stroke()}
      // a few pixels keep orbiting the step: the signals it came from
      if(!still)for(var o2=0;o2<14;o2++){var oa=t*(.5+o2%3*.15)+o2*.45,orr=S*(1.9+(o2%4)*.22);var ox=cx+Math.cos(oa)*orr,oy=cy+Math.sin(oa)*orr*.62;
        ctx.fillStyle=(o2%3===0?'rgba(242,9,110,':'rgba(138,79,224,')+(.6*oneK)+')';var oz=2+(o2%3);ctx.fillRect(ox-oz/2,oy-oz/2,oz,oz)}
      ctx.save();ctx.translate(cx,cy);ctx.rotate(still?0:Math.sin(t*.6)*.06*oneK+.785*(1-oneK));
      ctx.shadowColor='rgba(242,9,110,.55)';ctx.shadowBlur=60*oneK;ctx.fillStyle='rgba(242,9,110,'+oneK+')';rrect(-S/2,-S/2,S,S,un*5);ctx.fill();ctx.shadowBlur=0;
      var ck=sm((oneK-.35)/.65),cs=un*28*(1+(1-ck)*.9);
      if(ck>0){corners(0,0,cs,un*15,Math.max(2,un*5),'rgba(13,18,76,'+ck+')');
        ctx.fillStyle='rgba(184,125,255,'+sm((oneK-.8)/.2)+')';[[0,-1],[0,1],[-1,0],[1,0]].forEach(function(d){var tx=d[0]*un*17.5,ty=d[1]*un*17.5,tw=d[0]?un*7:un*4,th=d[0]?un*4:un*7;rrect(tx-tw/2,ty-th/2,tw,th,Math.min(tw,th)/2);ctx.fill()})}
      ctx.restore();
      ctx.fillStyle='rgba(13,18,76,'+oneK+')';ctx.font='500 11px JetBrains Mono';ctx.textAlign='center';ctx.fillText(tr('1 NEXT STEP · TODAY'),cx,cy+un*36+28);ctx.textAlign='start';
    }
  }
  function glow(e){var b=e.currentTarget,r=b.getBoundingClientRect();b.style.setProperty('--x',(e.clientX-r.left)+'px');b.style.setProperty('--y',(e.clientY-r.top)+'px')}
  var cards=root.querySelectorAll('.lp-b');cards.forEach(function(b){b.addEventListener('pointermove',glow)});
  // the feature cards: each one reveals as it comes into view, its bars grow and its numbers count up from zero
  var io=new IntersectionObserver(function(es){es.forEach(function(e){if(!e.isIntersecting)return;var el=e.target;io.unobserve(el);el.classList.add('lp-vis');
      if(still)return;el.querySelectorAll('[data-n]').forEach(function(n){var to=+n.getAttribute('data-n'),t0=performance.now()+250;n.textContent='0';
        (function tick(now){var k=Math.max(0,Math.min(1,(now-t0)/1100)),e2=1-Math.pow(1-k,3);n.textContent=String(Math.round(to*e2));if(k<1&&alive)requestAnimationFrame(tick)})(t0)})})},
    {threshold:.2,rootMargin:'0px 0px -8% 0px'});
  root.querySelectorAll('.lp-rv').forEach(function(el){io.observe(el)});
  addEventListener('resize',size);size();raf=requestAnimationFrame(frame);
  return function(){alive=false;cancelAnimationFrame(raf);clearInterval(iv);io.disconnect();removeEventListener('pointermove',onMove);removeEventListener('resize',size);cards.forEach(function(b){b.removeEventListener('pointermove',glow)})};

}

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
