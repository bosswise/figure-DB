/* 이미지 클릭 확대 라이트박스: 상세 메인 사진·공식 갤러리·글 첨부 이미지 */
(function(){'use strict';
var SEL='#mainImg,.official-gallery img,.cm-embed-img img,.event-card img';
var box,imgEl,countEl,list=[],idx=0;
function ensure(){if(box)return;
box=document.createElement('div');box.className='lightbox';box.hidden=true;
box.innerHTML='<button class="lb-close" aria-label="닫기">×</button><button class="lb-prev" aria-label="이전 사진">‹</button><img alt=""><button class="lb-next" aria-label="다음 사진">›</button><span class="lb-count"></span>';
document.body.appendChild(box);imgEl=box.querySelector('img');countEl=box.querySelector('.lb-count');
box.addEventListener('click',function(e){if(e.target===box||e.target.classList.contains('lb-close'))close();
if(e.target.classList.contains('lb-prev'))step(-1);if(e.target.classList.contains('lb-next'))step(1);});
document.addEventListener('keydown',function(e){if(box.hidden)return;
if(e.key==='Escape')close();if(e.key==='ArrowLeft')step(-1);if(e.key==='ArrowRight')step(1);});}
function show(){imgEl.src=list[idx];countEl.textContent=(idx+1)+' / '+list.length;
box.querySelector('.lb-prev').style.display=list.length>1?'':'none';
box.querySelector('.lb-next').style.display=list.length>1?'':'none';}
function step(d){idx=(idx+d+list.length)%list.length;show();}
function close(){box.hidden=true;document.body.style.overflow='';}
document.addEventListener('click',function(e){var t=e.target.closest?e.target.closest(SEL):null;if(!t)return;
var gal=t.closest('.gallery');if(gal&&gal.classList.contains('adult-gated')&&!gal.classList.contains('adult-open'))return;
e.preventDefault();ensure();
var thumbs=document.querySelectorAll('.thumbs button[data-full]');
if(t.id==='mainImg'&&thumbs.length){list=[].map.call(thumbs,function(b){return b.dataset.full;});
idx=Math.max(0,list.indexOf(t.getAttribute('src')));}
else{var scope=t.closest('.official-gallery,.cm-post-body,.cm-body')||document;
var imgs=scope.querySelectorAll(SEL);list=[].map.call(imgs,function(i){return i.currentSrc||i.src;});
idx=Math.max(0,[].indexOf.call(imgs,t));}
box.hidden=false;document.body.style.overflow='hidden';show();});
})();
