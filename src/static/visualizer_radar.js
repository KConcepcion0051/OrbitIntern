import {COLORS,CATEGORIES} from './visualizer_force.js';
export class RadarVisualizer {
  constructor(canvas){this.canvas=canvas;this.ctx=canvas.getContext('2d');this.roles=[];this.active=false;this.running=false;this.reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;this.observer=new ResizeObserver(()=>this.resize());this.observer.observe(canvas.parentElement);this.resize();this.animate=this.animate.bind(this);requestAnimationFrame(this.animate);}
  resize(){const box=this.canvas.parentElement.getBoundingClientRect();this.w=box.width;this.h=box.height;const dpr=Math.min(devicePixelRatio||1,2);this.canvas.width=this.w*dpr;this.canvas.height=this.h*dpr;this.ctx.setTransform(dpr,0,0,dpr,0,0);}
  reset(){this.roles=[];this.running=false;}
  add(role){if(this.roles.length<300)this.roles.push({...role,birth:performance.now()});}
  update(role){const index=this.roles.findIndex(item=>item.id===role.id);if(index>=0)this.roles[index]={...role,birth:this.roles[index].birth};}
  remove(id){this.roles=this.roles.filter(item=>item.id!==id);}
  animate(now){requestAnimationFrame(this.animate);if(!this.active||document.hidden)return;this.draw(now);}
  draw(now){const c=this.ctx,w=this.w,h=this.h,r=Math.min(w*.34,h*.34);c.clearRect(0,0,w,h);c.save();c.translate(w/2,h*.44);
    [.25,.5,.75,1].forEach(f=>{c.beginPath();c.arc(0,0,r*f,0,Math.PI*2);c.strokeStyle='#d8e3d2';c.lineWidth=1;c.stroke();});
    CATEGORIES.forEach((category,i)=>{const a=i*Math.PI/2-Math.PI/2;c.beginPath();c.moveTo(0,0);c.lineTo(Math.cos(a)*r,Math.sin(a)*r);c.strokeStyle='#dce6d6';c.stroke();const middle=a+Math.PI/4;c.font='8px Arial';c.textAlign='center';c.fillStyle=COLORS[category];c.fillText(category==='.gov'?'GOVERNMENT':category.toUpperCase(),Math.cos(middle)*(r+23),Math.sin(middle)*(r+23));});
    c.fillStyle='#a0b294';c.font='8px Arial';c.textAlign='left';c.fillText('90%',5,-r*.2);c.fillText('50%',5,-r*.95);
    const sweep=this.reduced||!this.running?-.7:(now/2200)%(Math.PI*2);for(let i=30;i>=0;i--){c.beginPath();c.moveTo(0,0);c.arc(0,0,r,sweep-i*.015,sweep-(i-1)*.015);c.closePath();c.fillStyle=`rgba(105,159,127,${.10*(1-i/31)})`;c.fill();}c.beginPath();c.moveTo(0,0);c.lineTo(Math.cos(sweep)*r,Math.sin(sweep)*r);c.strokeStyle='#86b29d';c.stroke();
    this.roles.forEach(role=>{const index=Math.max(0,CATEGORIES.indexOf(role.category));const seed=parseInt(role.id.slice(0,6),16)||1;const angle=index*Math.PI/2-Math.PI/2+.12+(seed%1000)/1000*(Math.PI/2-.24);const distance=Math.max(.07,Math.min(1,(100-role.score)/50))*r;const x=Math.cos(angle)*distance,y=Math.sin(angle)*distance;c.beginPath();c.arc(x,y,role.score>=75?3.5:2.5,0,Math.PI*2);c.fillStyle=COLORS[role.category]||COLORS.Community;c.fill();const age=(now-role.birth)/1500;if(age<1&&!this.reduced){c.beginPath();c.arc(x,y,4+age*12,0,Math.PI*2);c.strokeStyle=COLORS[role.category]+'60';c.stroke();}});
    c.beginPath();c.arc(0,0,5,0,Math.PI*2);c.fillStyle='#5c8050';c.fill();c.restore();c.font='9px Arial';c.fillStyle='#9da991';c.textAlign='center';c.fillText('Higher match, closer to you · scores below 50% at the perimeter',w/2,h-20);
  }
}
