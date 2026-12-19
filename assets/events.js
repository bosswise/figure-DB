(function(){
  var dataEl=document.getElementById('eventsData');
  if(!dataEl) return;
  var events=JSON.parse(dataEl.textContent);
  var today=new Date(); today.setHours(0,0,0,0);
  function d(s){var p=s.split('-');return new Date(+p[0],+p[1]-1,+p[2]);}
  function fmt(s){return s.replace(/-/g,'.');}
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
      return '<article class="event-card'+(st[1]==='ended'?' ended':'')+'">'
        +'<div class="event-top"><span class="event-badge '+st[1]+'">'+st[0]+'</span>'
        +'<span class="event-type">'+type+'</span><span class="event-city">'+e.city+'</span></div>'
        +'<h3>'+e.title+'</h3>'
        +'<p class="event-date">'+fmt(e.start)+' – '+fmt(e.end)+'</p>'
        +'<p class="event-venue">'+e.venue+(e.address?' · '+e.address:'')+'</p>'
        +(e.note?'<p class="event-note">'+e.note+'</p>':'')
        +'<p class="event-series">'+(e.series||[]).join(' · ')+'</p>'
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
      var n=events.filter(function(e){return e.start<=ds&&ds<=e.end;}).length;
      var cls='cal-cell'+(n?' has':'')+(state.date===ds?' on':'')
        +(ds===(today.getFullYear()+'-'+String(today.getMonth()+1).padStart(2,'0')+'-'+String(today.getDate()).padStart(2,'0'))?' today':'');
      html+='<button type="button" class="'+cls+'" data-date="'+ds+'" '+(n?'':'disabled')+'>'
        +day+(n?'<small>'+n+'</small>':'')+'</button>';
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
