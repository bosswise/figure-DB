(function(){
  var dataEl=document.getElementById('eventsData');
  if(!dataEl) return;
  var events=JSON.parse(dataEl.textContent);
  var today=new Date(); today.setHours(0,0,0,0);
  function d(s){var p=s.split('-');return new Date(+p[0],+p[1]-1,+p[2]);}
  function fmt(s){return s.replace(/-/g,'.');}
  function esc(x){return String(x||'').replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  var tip=document.createElement('div');tip.className='event-tip';tip.setAttribute('role','tooltip');document.body.appendChild(tip);
  function showTip(html,x,y){tip.innerHTML=html;tip.classList.add('on');moveTip(x,y);}
  function moveTip(x,y){var w=tip.offsetWidth,h=tip.offsetHeight;tip.style.left=Math.min(x+16,innerWidth-w-12)+'px';tip.style.top=Math.max(12,Math.min(y+16,innerHeight-h-12))+'px';}
  function hideTip(){tip.classList.remove('on');}
  function tipHtml(e){var st=status(e);return (e.image?'<img src="'+esc(e.image)+'" alt="">':'')+'<b>'+esc(e.title)+'</b><span>'+st[0]+' · '+fmt(e.start)+' – '+fmt(e.end)+'</span><span>'+esc(e.venue)+'</span>'+(e.note?'<span>'+esc(e.note)+'</span>':'');}
  var state={type:'all',city:'all',q:'',date:null,showEnded:false};
  var list=document.getElementById('eventList');
  var count=document.getElementById('eventCount');
  var calTitle=document.getElementById('calTitle');
  var calGrid=document.getElementById('calGrid');
  var cur=new Date(today.getFullYear(),today.getMonth(),1);
  // 행사가 있는 달 범위를 벗어나지 않게
  var months=events.flatMap(function(e){return [e.start.slice(0,7),e.end.slice(0,7)];}).sort();
  function status(e){
    if(today>d(e.end)) return ['종료','ended'];
    if(today<d(e.start)) return ['예정','upcoming'];
    var left=Math.round((d(e.end)-today)/86400000);
    if(left<=3) return ['종료 임박 D-'+left,'soon'];
    return ['진행 중','live'];
  }
  function match(e){
    if(state.type!=='all'&&e.type!==state.type) return false;
    if(state.city!=='all'&&(e.city||'').indexOf(state.city)<0) return false;
    if(state.date&&!(e.start<=state.date&&state.date<=e.end)) return false;
    if(!state.showEnded&&today>d(e.end)) return false;
    if(state.q){
      var hay=(e.title+' '+(e.series||[]).join(' ')+' '+e.venue+' '+(e.city||'')).toLowerCase();
      if(hay.indexOf(state.q.toLowerCase())<0) return false;
    }
    return true;
  }
  function render(){
    var rows=events.filter(match).sort(function(a,b){return a.end<b.end?-1:1;});
    count.textContent=rows.length+'건';
    if(!rows.length){list.innerHTML='<p class="event-empty">조건에 맞는 행사가 없습니다. 필터를 바꿔 보세요.</p>';return;}
    list.innerHTML=rows.map(function(e){
      var st=status(e);
      var type=e.type==='popup'?'팝업스토어':(e.type==='fair'?'페어':e.type);
      return '<article class="event-card'+(st[1]==='ended'?' ended':'')+'" data-ev-id="'+e.id+'">'+(e.image?'<figure class="event-img"><img src="'+esc(e.image)+'" alt="'+esc(e.title)+' 공식 이미지" loading="lazy" referrerpolicy="no-referrer"><figcaption>'+esc(e.image_credit||'공식 이미지')+'</figcaption></figure>':'')
        +'<div class="event-top"><span class="event-badge '+st[1]+'">'+st[0]+'</span>'
        +'<span class="event-type">'+type+'</span><span class="event-city">'+e.city+'</span></div>'
        +'<h3>'+e.title+'</h3>'
        +'<p class="event-date">'+fmt(e.start)+' – '+fmt(e.end)+'</p>'
        +'<p class="event-venue">'+e.venue+(e.address?' · '+e.address:'')+'</p>'
        +(e.note?'<p class="event-note">'+e.note+'</p>':'')
        +'<p class="event-series">'+(e.series||[]).join(' · ')+'</p>'
        +((e.catalog_links||[]).length?'<p class="event-catalog">'+e.catalog_links.map(function(l){
            return '<a href="'+esc(l.href)+'">도감에서 '+esc(l.label)+' '+l.count+'점 보기 →</a>';}).join('')+'</p>':'')
        +'<div class="event-foot"><span>출처: '+e.source_name+' · '+fmt(e.checked_at)+' 확인</span>'
        +(e.source_url?'<a class="shop" href="'+e.source_url+'" target="_blank" rel="noopener">공식 안내 보기</a>':'')
        +'</div></article>';
    }).join('');
  }
  function renderCal(){
    var y=cur.getFullYear(),m=cur.getMonth();
    calTitle.textContent=y+'년 '+(m+1)+'월';
    var first=new Date(y,m,1),startDay=first.getDay();
    var days=new Date(y,m+1,0).getDate();
    var html=['일','월','화','수','목','금','토'].map(function(w){return '<span class="cal-dow">'+w+'</span>';}).join('');
    for(var i=0;i<startDay;i++) html+='<span class="cal-cell empty"></span>';
    for(var day=1;day<=days;day++){
      var ds=y+'-'+String(m+1).padStart(2,'0')+'-'+String(day).padStart(2,'0');
      var dayEvents=events.filter(function(e){return e.start<=ds&&ds<=e.end;});
      var n=dayEvents.length;
      var cls='cal-cell'+(n?' has':'')+(state.date===ds?' on':'')
        +(ds===(today.getFullYear()+'-'+String(today.getMonth()+1).padStart(2,'0')+'-'+String(today.getDate()).padStart(2,'0'))?' today':'');
      var chips=dayEvents.slice(0,3).map(function(e){return '<span class="cal-chip" data-ev-id="'+e.id+'">'+esc((e.series&&e.series[0])||e.title)+'</span>';}).join('')
        +(n>3?'<span class="cal-chip more">+'+(n-3)+'건</span>':'');
      html+='<button type="button" class="'+cls+'" data-date="'+ds+'" '+(n?'':'disabled')+' aria-label="'+ds+' 행사 '+n+'건">'
        +'<span class="cal-day">'+day+(n?'<small>'+n+'</small>':'')+'</span>'+chips+'</button>';
    }
    calGrid.innerHTML=html;
    calGrid.querySelectorAll('.cal-cell.has').forEach(function(b){
      b.addEventListener('click',function(){
        state.date=state.date===b.dataset.date?null:b.dataset.date;
        render();renderCal();
      });
    });
    var ym=y+'-'+String(m+1).padStart(2,'0');
    document.getElementById('calPrev').disabled=ym<=months[0];
    document.getElementById('calNext').disabled=ym>=months[months.length-1];
  }
  document.addEventListener('mousemove',function(ev){
    var chip=ev.target.closest&&ev.target.closest('[data-ev-id]');
    var cell=ev.target.closest&&ev.target.closest('.cal-cell.has');
    if(chip){var e=events.find(function(x){return x.id===chip.dataset.evId;});if(e){showTip(tipHtml(e),ev.clientX,ev.clientY);return;}}
    if(cell){var ds=cell.dataset.date;var list2=events.filter(function(e){return e.start<=ds&&ds<=e.end;});
      showTip('<b>'+ds.replace(/-/g,'.')+' 행사 '+list2.length+'건</b>'+list2.map(function(e){return '<span>'+esc(e.title)+' · '+esc(e.venue)+'</span>';}).join(''),ev.clientX,ev.clientY);return;}
    hideTip();
  });
  document.addEventListener('mouseleave',hideTip);
  document.querySelectorAll('[data-ev-filter]').forEach(function(b){
    b.addEventListener('click',function(){
      var k=b.dataset.evFilter;
      state[k]=b.dataset.value;
      document.querySelectorAll('[data-ev-filter="'+k+'"]').forEach(function(x){
        x.classList.toggle('on',x===b);});
      render();
    });
  });
  var q=document.getElementById('eventSearch');
  if(q) q.addEventListener('input',function(){state.q=q.value.trim();render();});
  var ended=document.getElementById('eventEnded');
  if(ended) ended.addEventListener('change',function(){state.showEnded=ended.checked;render();});
  document.getElementById('calPrev').addEventListener('click',function(){
    cur=new Date(cur.getFullYear(),cur.getMonth()-1,1);renderCal();});
  document.getElementById('calNext').addEventListener('click',function(){
    cur=new Date(cur.getFullYear(),cur.getMonth()+1,1);renderCal();});
  render();renderCal();
})();
