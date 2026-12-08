export const COLORS = {'.gov':'#8394ce',Enterprise:'#709864',Regional:'#d3a166',Community:'#60a8a1'};
export const CATEGORIES = Object.keys(COLORS);

export class ForceVisualizer {
  constructor(canvas) {
    this.canvas=canvas; this.ctx=canvas.getContext('2d'); this.nodes=[]; this.active=true; this.running=false;
    this.reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.observer=new ResizeObserver(()=>this.resize()); this.observer.observe(canvas.parentElement);
    this.resize(); this.frame=0; this.animate=this.animate.bind(this); requestAnimationFrame(this.animate);
  }
  resize() { const box=this.canvas.parentElement.getBoundingClientRect(); this.w=box.width; this.h=box.height; const dpr=Math.min(devicePixelRatio||1,2); this.canvas.width=this.w*dpr; this.canvas.height=this.h*dpr; this.ctx.setTransform(dpr,0,0,dpr,0,0); }
  reset(){ this.nodes=[]; this.running=false; }
  add(role){ if(this.nodes.length>=180)return; const i=CATEGORIES.indexOf(role.category); const seed=parseInt(role.id.slice(0,6),16)||this.nodes.length; const angle=seed%628/100; this.nodes.push({id:role.id,category:role.category,score:role.score,x:Math.cos(angle)*30,y:Math.sin(angle)*30,vx:0,vy:0,birth:performance.now(),seed,index:i<0?0:i}); }
  update(role){ const node=this.nodes.find(item=>item.id===role.id); if(node)node.score=role.score; }
  remove(id){ this.nodes=this.nodes.filter(item=>item.id!==id); }
  clusters(){ const rx=Math.min(this.w*.29,170), ry=this.h*.24; return CATEGORIES.map((category,i)=>({category,x:Math.cos(-Math.PI*.8+i*Math.PI/2)*rx,y:Math.sin(-Math.PI*.8+i*Math.PI/2)*ry})); }
  animate(now){ requestAnimationFrame(this.animate); if(!this.active||document.hidden)return; if(this.reduced&&++this.frame%12!==0)return; this.draw(now); }
  draw(now){
    const c=this.ctx,w=this.w,h=this.h,cx=w/2,cy=h*.43,clusters=this.clusters(); c.clearRect(0,0,w,h);c.save();c.translate(cx,cy);
    [48,95,145].forEach(r=>{c.beginPath();c.arc(0,0,r,0,Math.PI*2);c.strokeStyle='#eaf0e280';c.lineWidth=1;c.stroke();});
    clusters.forEach((p,i)=>{c.beginPath();c.moveTo(0,0);c.quadraticCurveTo(p.x*.3,p.y*.85,p.x,p.y);c.strokeStyle=COLORS[p.category]+'55';c.setLineDash([3,5]);c.stroke();c.setLineDash([]);
      if(this.running&&!this.reduced){const t=(now/2400+i*.2)%1;c.beginPath();c.arc(p.x*t,p.y*t,2,0,Math.PI*2);c.fillStyle=COLORS[p.category];c.fill();}
    });
    this.nodes.forEach((node,i)=>{const p=clusters[node.index],angle=node.seed%628/100,radius=24+(node.seed%34); const targetX=p.x+Math.cos(angle)*radius,targetY=p.y+Math.sin(angle)*radius;
      if(this.reduced){node.x=targetX;node.y=targetY;}else{node.vx+=(targetX-node.x)*.025;node.vy+=(targetY-node.y)*.025;for(let j=0;j<i;j++){const other=this.nodes[j],dx=node.x-other.x,dy=node.y-other.y,dist=Math.max(4,dx*dx+dy*dy);if(dist<700){node.vx+=dx/dist*.9;node.vy+=dy/dist*.9;}}node.vx*=.78;node.vy*=.78;node.x+=node.vx;node.y+=node.vy;}
      c.beginPath();c.moveTo(p.x,p.y);c.lineTo(node.x,node.y);c.strokeStyle=COLORS[p.category]+'30';c.stroke();c.beginPath();c.arc(node.x,node.y,2+node.score/40,0,Math.PI*2);c.fillStyle=COLORS[p.category]+'ba';c.fill(); const age=(now-node.birth)/1600;if(age<1&&!this.reduced){c.beginPath();c.arc(node.x,node.y,5+age*14,0,Math.PI*2);c.strokeStyle=COLORS[p.category]+Math.round((1-age)*140).toString(16).padStart(2,'0');c.stroke();}
    });
    clusters.forEach(p=>{c.beginPath();c.arc(p.x,p.y,17,0,Math.PI*2);c.fillStyle='#fff';c.fill();c.strokeStyle=COLORS[p.category]+'70';c.stroke();c.beginPath();c.arc(p.x,p.y,5,0,Math.PI*2);c.fillStyle=COLORS[p.category];c.fill();c.font='9px Arial';c.textAlign='center';c.fillStyle='#8b9780';c.fillText(p.category==='.gov'?'GOVERNMENT':p.category.toUpperCase(),p.x,p.y+34);});
    c.shadowColor='#b8c9a6';c.shadowBlur=20;c.beginPath();c.arc(0,0,28,0,Math.PI*2);c.fillStyle='#f2f6ed';c.fill();c.shadowBlur=0;c.strokeStyle='#c4d3b6';c.stroke();c.beginPath();c.arc(0,0,20,0,Math.PI*2);c.strokeStyle='#dce5d3';c.stroke();c.fillStyle='#65814f';c.font='10px Arial';c.textAlign='center';c.fillText('YOU',0,4);c.restore();
  }
}
