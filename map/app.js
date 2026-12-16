/* 商圈地圖改版示意（兩套方案共用程式）。window.PLAN = 1 或 2。
   屋齡、捷運、充電、實價登錄筆數的算法照原本 map/index.html，不改口徑。 */
(function(){
  var PLAN=window.PLAN||1;
  // ── 屋齡（照原檔）
  function twToday(){var n=new Date(Date.now()+8*3600*1000);return {y:n.getUTCFullYear(),m:n.getUTCMonth()+1}}
  function ageInfo(built){
    var t=twToday(),m=/民國(\d+)年(?:(\d+)月)?/.exec(built||'');
    if(!m)return {kind:'build'};
    if(!m[2])return {kind:'nomonth'};
    var months=(t.y-(+m[1]+1911))*12+(t.m-(+m[2]));
    if(months<0)return {kind:'build'};
    return {kind:'age',months:months,years:Math.floor(months/12)};
  }
  function ageText(built){var i=ageInfo(built);if(i.kind==='nomonth')return '待查證完工月份';if(i.kind!=='age')return '';return i.years<1?'未滿 1 年':i.years+' 年'}
  var AGES=[{id:'a3',name:'3年內（新成屋）',max:36},{id:'a5',name:'3～5年',max:60},{id:'a10',name:'5～10年',max:120},{id:'a20',name:'10～20年',max:240},{id:'a30',name:'20～30年',max:360},{id:'a30p',name:'30年以上',max:Infinity},{id:'nomonth',name:'完工月份待查'},{id:'build',name:'興建中'}];
  function ageBucket(c){var i=ageInfo(c.built);if(i.kind!=='age')return i.kind;for(var k=0;k<AGES.length;k++){if(AGES[k].max!=null&&i.months<AGES[k].max)return AGES[k].id}return 'a30p'}
  function evStale(d){var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(d||'');if(!m)return true;var t=new Date(Date.now()+8*3600*1000);return (Date.UTC(t.getUTCFullYear(),t.getUTCMonth(),t.getUTCDate())-Date.UTC(+m[1],+m[2]-1,+m[3]))/864e5>365}
  var EV_MAP={existing_needs_approval:'既有大樓，加裝需經管委會同意與用電評估',law_space_108:'依法預留裝設空間（新建物）',ntpc_conduit_111:'依新北規定預留管線',no_parking:'社區無附設汽車停車位'};
  function evText(ev){var st=(ev&&ev.status)||[];if(!st.length||st.indexOf('unverified')>=0)return '';var out=[];st.forEach(function(t){if(EV_MAP[t])out.push(EV_MAP[t])});
    var m=/^(\d{4})-(\d{2})/.exec(ev.verified_at||''),when=m?'（查證日 '+m[1]+'/'+m[2]+(evStale(ev.verified_at)?'，待重新確認':'')+'）':'（待重新確認）';
    if(st.indexOf('has_shared_charging')>=0)out.push('社區設有公共充電'+when);if(st.indexOf('has_private_installed')>=0)out.push('已有住戶在自有車位裝設'+when);return out.join('・')}
  function mrtMin(t){var m=/(\d+)\s*分鐘/.exec(t||'');return m?+m[1]:null}
  function mrtStation(t){var m=/^(.*?站)/.exec(t||'');return m?m[1]:''}
  var MRTS=[{id:'m5',name:'5分鐘內',test:function(n){return n!==null&&n<=5}},{id:'m10',name:'6～10分鐘',test:function(n){return n!==null&&n>5&&n<=10}},{id:'m10p',name:'超過10分鐘',test:function(n){return n!==null&&n>10}},{id:'mna',name:'未標示',test:function(n){return n===null}}];
  function mrtBucket(n){for(var i=0;i<MRTS.length;i++){if(MRTS[i].test(n))return MRTS[i].id}return 'mna'}
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(m){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m]})}
  function narrow(){return window.innerWidth<=860}
  function shortArea(n){return String(n||'').replace('生活圈','').replace('江翠北側重劃區','江翠重劃區')}

  // ── 地圖
  var mobile=L.Browser.mobile;
  var map=L.map('map',{maxZoom:19,scrollWheelZoom:true,dragging:!mobile,tap:false,zoomControl:false}).setView([25.021,121.470],15);
  L.control.zoom({position:'bottomright'}).addTo(map);window._map=map;
  /* 江翠北側重劃區範圍：預設關閉，勾了才載入 */
  (function(){var layer=null,box=L.control({position:'topright'});
    box.onAdd=function(){var d=L.DomUtil.create('div','redev');d.innerHTML='<label><input type="checkbox"> 重劃區範圍</label><div class="redev-note" hidden></div>';var info='江翠北側重劃區（江翠綠能水岸特區）<br>資料來源：新北市政府地政局圖層（2026-11-18 取得之轉存檔），以主管機關公告為準<br>單元名稱依新北市細部計畫發展單元；F、G 地政局公告合為 FG 重劃區辦理（以文化路、華江橋相隔）';d.querySelector('.redev-note').innerHTML=narrow()?info:'<details><summary>說明</summary>'+info+'</details>';
      L.DomEvent.disableClickPropagation(d);var c=d.querySelector('input'),note=d.querySelector('.redev-note');
      c.onchange=function(){note.hidden=!c.checked;if(!c.checked){if(layer)map.removeLayer(layer);return}
        if(layer){layer.addTo(map);return}c.disabled=true;
        fetch('redev.geojson?v=2').then(function(r){if(!r.ok)throw 0;return r.json()}).then(function(g){
          layer=L.geoJSON(g,{interactive:false,style:{color:'#7C3AED',weight:2,fillColor:'#7C3AED',fillOpacity:.1},
            onEachFeature:function(f,l){l.bindTooltip(f.properties.unit+' 單元',{permanent:true,direction:'center',className:'redev-lbl'})}}).addTo(map);
          map.fitBounds(layer.getBounds());c.disabled=false
        }).catch(function(){c.checked=false;c.disabled=false;note.hidden=false;note.textContent='範圍資料載入失敗，請稍後再試'})};
      return d};box.addTo(map)})();
  if(PLAN===2&&L.maplibreGL){
    // OpenFreeMap Positron（向量底圖，免金鑰、可商用；署名見右下角）。地名改用中文 name 欄位。
    var gl=L.maplibreGL({style:'https://tiles.openfreemap.org/styles/positron',attribution:'<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> © <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> 資料 © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap 貢獻者</a>'}).addTo(map);
    var mm=gl.getMaplibreMap();
    mm.on('load',function(){mm.getStyle().layers.forEach(function(l){if(l.layout&&l.layout['text-field']&&String(JSON.stringify(l.layout['text-field'])).indexOf('name')>=0)mm.setLayoutProperty(l.id,'text-field',['coalesce',['get','name:zh-Hant'],['get','name:zh'],['get','name']])})});
  }else{
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap 貢獻者</a>'}).addTo(map);
  }
  if(mobile){
    var hint=document.getElementById('touchHint'),ht=null,mc=map.getContainer();
    mc.addEventListener('touchmove',function(e){if(e.touches.length!==1)return;hint.classList.add('show');clearTimeout(ht);ht=setTimeout(function(){hint.classList.remove('show')},1200)},{passive:true});
  }

  window.LAYOUTS={};window.UNITS=[];
  fetch('../data/layout/index.json',{cache:'no-cache'}).then(function(r){return r.ok?r.json():null}).then(function(j){window.LAYOUTS=j&&j.layouts||{}}).catch(function(){});
  window.LAYOUT7=[];fetch('../data/layout/v7.json',{cache:'no-cache'}).then(function(r){return r.ok?r.json():null}).then(function(j){window.LAYOUT7=j&&j.layouts||[]}).catch(function(){});
  fetch('../data/units/index.json',{cache:'no-cache'}).then(function(r){return r.ok?r.json():null}).then(function(j){window.UNITS=j&&j.units||[]}).catch(function(){});
  var unitSum={};
  function fillDeals(root){
    var td=root&&root.querySelector('.u-deals');if(!td)return;var n=td.getAttribute('data-n');
    function show(g){if(!g||!g.summary){td.textContent='見「看每戶成交實價」';return}td.textContent='有成交 '+g.summary.units+' 戶、共 '+g.summary.deals+' 筆（'+(g.cutoff||'')+'；已排除特殊交易與預售屋）'}
    if(unitSum[n]!==undefined){show(unitSum[n]);return}
    fetch('../data/units/'+encodeURIComponent(n)+'.grid.json',{cache:'no-cache'}).then(function(r){return r.ok?r.json():null}).then(function(g){unitSum[n]=g;show(g)}).catch(function(){show(null)});
  }

  // ── 手機底部資料卡
  var sheet=document.getElementById('sheet'),sheetBody=document.getElementById('sheetBody');
  function openSheet(html){sheetBody.innerHTML=html;sheetBody.scrollTop=0;sheet.classList.add('open');document.body.classList.add('sheet-open');fillDeals(sheetBody)}
  function closeSheet(){if(!sheet.classList.contains('open'))return;sheet.classList.remove('open');document.body.classList.remove('sheet-open');select(null)}
  document.getElementById('sheetX').addEventListener('click',closeSheet);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){closeSheet();closeCard();closePops();closeFsheet()}});

  fetch('../data/communities.json',{cache:'no-cache'}).then(function(r){return r.json()}).then(init).catch(function(e){console.error(e);document.getElementById('list').innerHTML='<li class="empty">社區資料載入失敗，請重新整理頁面。</li>'});

  var items=[],cluster,cur=null,select=function(){},closeCard=function(){},closePops=function(){},closeFsheet=function(){};
  function init(D){
    var areaById={},areaOrder={};D.areas.forEach(function(a,i){areaById[a.id]=a;areaOrder[a.id]=i});
    var sel={area:{},age:{},mrt:{}};   // 空的＝全部
    items=D.communities.map(function(c,i){
      var a=areaById[c.area]||{name:''},mn=mrtMin(c.mrt),ai=ageInfo(c.built);
      var x={c:c,a:a,i:i,area:c.area,age:ageBucket(c),months:ai.kind==='age'?ai.months:(ai.kind==='build'?-1:null),min:mn,mrt:mrtBucket(mn)};
      x.m=L.marker([c.lat,c.lon],{icon:icon(x,false),title:c.name,riseOnHover:true});
      if(PLAN===2)x.m.bindTooltip(esc(c.name),{permanent:true,direction:'right',offset:[9,0],className:'cm-name'});
      x.m.on('click',function(){openCard(x)});
      return x;
    });
    function icon(x,on){
      if(PLAN===1){
        var tag=x.min!=null?'<i>捷運 '+x.min+' 分</i>':(x.age==='build'?'<i>興建中</i>':'');
        return L.divIcon({className:'',iconSize:[0,0],iconAnchor:[0,0],html:'<div class="pill'+(on?' on':'')+'"><b>'+esc(x.c.name)+'</b>'+tag+'</div>'});
      }
      return L.divIcon({className:'',iconSize:[22,22],iconAnchor:[11,11],html:'<div class="dot2 '+x.mrt+(on?' on':'')+'"></div>'});
    }
    // 生活圈名稱被數字圓圈或社區名稱蓋到時先藏起來，免得字疊在一起
    var hideLbl=function(){var bs=[].map.call(document.querySelectorAll('#map .clu,#map .pill'),function(e){return e.getBoundingClientRect()});
      document.querySelectorAll('#map .area-lbl').forEach(function(l){var r=l.getBoundingClientRect();l.classList.toggle('cover',bs.some(function(b){return !(b.right<r.left-4||b.left>r.right+4||b.bottom<r.top-4||b.top>r.bottom+4)}))})};
    map.on('zoomend moveend',function(){setTimeout(hideLbl,350)});setTimeout(hideLbl,1200);
    cluster=L.markerClusterGroup({maxClusterRadius:function(z){return PLAN===1?(z<=15?95:z===16?70:z===17?40:0):(z<=14?70:z<=15?50:z===16?48:0)},disableClusteringAtZoom:PLAN===1?19:17,showCoverageOnHover:false,spiderfyOnMaxZoom:true,
      iconCreateFunction:function(cl){var n=cl.getChildCount();return L.divIcon({className:'',iconSize:[0,0],iconAnchor:[0,0],html:'<div class="clu" style="--s:'+(n<5?38:n<10?44:52)+'px" title="這裡有 '+n+' 個社區，點一下放大"><b>'+n+'</b><span>個社區</span></div>'})}}).addTo(map);
    D.areas.forEach(function(a){
      if(a.lat==null)return;var n=items.filter(function(x){return x.area===a.id}).length;if(!n)return;
      L.marker([a.lat,a.lon],{interactive:false,keyboard:false,zIndexOffset:-500,icon:L.divIcon({className:'',iconSize:[0,0],iconAnchor:[0,0],html:'<div class="area-lbl">'+esc(a.name)+'</div>'})}).addTo(map);
    });
    function lblVis(){var z=map.getZoom(),k=map.getContainer().classList;k.toggle('z-far',z<=15);k.toggle('z-near',z>=16);k.toggle('hide-names',z<16)}
    map.on('zoomend',lblVis);lblVis();
    if(D.office)L.marker([D.office.lat,D.office.lon],{icon:L.divIcon({className:'',iconSize:null,iconAnchor:[13,13],html:'<div class="office-pin"><img src="../assets/brand/icon48.png" alt="" width="26" height="26"><span>林津陞</span></div>'}),title:D.office.name,zIndexOffset:-100}).addTo(map);

    // 選中的社區：從「自動合併」拿出來單獨放在地圖上，放大、加銅金光圈，一定看得到
    select=function(x){
      if(cur){map.removeLayer(cur.m);cur.m.setIcon(icon(cur,false));cur.m.setZIndexOffset(0);if(cur.vis)cluster.addLayer(cur.m)}
      cur=x;
      if(x){cluster.removeLayer(x.m);x.m.setIcon(icon(x,true));x.m.setZIndexOffset(1000);x.m.addTo(map)}
      Array.prototype.forEach.call(document.querySelectorAll('#list li'),function(li){li.classList.toggle('on',!!x&&li.getAttribute('data-i')==x.i)});
    };

    // ── 篩選
    var GROUPS=[{key:'area',label:'生活圈',defs:D.areas.map(function(a){return {id:a.id,name:a.name}})},{key:'age',label:'屋齡',defs:AGES},{key:'mrt',label:'捷運步行',defs:MRTS}];
    GROUPS.forEach(function(g){g.defs=g.defs.map(function(d){return {id:d.id,name:d.name,n:items.filter(function(x){return x[g.key]===d.id}).length}}).filter(function(d){return d.n>0})});
    function nSel(k){return Object.keys(sel[k]).length}
    function pass(x,skip){return ['area','age','mrt'].every(function(k){return k===skip||!nSel(k)||sel[k][x[k]]})}
    function setSel(k,id,on,single){if(single){sel[k]={};if(id)sel[k][id]=true}else{if(on)sel[k][id]=true;else delete sel[k][id]}render()}

    // 電腦版篩選列
    var fbar=document.getElementById('fbar');
    if(PLAN===1){
      GROUPS.forEach(function(g){
        var w=document.createElement('div');w.className='dd';
        w.innerHTML='<button type="button" class="dd-b" aria-expanded="false"><span class="dd-l">'+g.label+'</span><span class="dd-v" data-k="'+g.key+'">全部</span><span class="car">▾</span></button><div class="dd-p" hidden><div class="dd-h">'+g.label+'<button type="button" class="dd-all">全部</button></div><div class="dd-o"></div></div>';
        var o=w.querySelector('.dd-o');
        g.defs.forEach(function(d){var lb=document.createElement('label');lb.className='opt';lb.innerHTML='<input type="checkbox" data-k="'+g.key+'" value="'+d.id+'"><span>'+esc(d.name)+'</span><em data-c="'+g.key+':'+d.id+'">'+d.n+'</em>';lb.firstChild.addEventListener('change',function(){setSel(g.key,d.id,this.checked)});o.appendChild(lb)});
        w.querySelector('.dd-all').addEventListener('click',function(){sel[g.key]={};render()});
        var b=w.querySelector('.dd-b'),p=w.querySelector('.dd-p');
        b.addEventListener('click',function(e){e.stopPropagation();var open=p.hidden;closePops();p.hidden=!open;b.setAttribute('aria-expanded',open?'true':'false')});
        p.addEventListener('click',function(e){e.stopPropagation()});
        fbar.appendChild(w);
      });
      closePops=function(){Array.prototype.forEach.call(document.querySelectorAll('.dd-p'),function(p){p.hidden=true});Array.prototype.forEach.call(document.querySelectorAll('.dd-b'),function(b){b.setAttribute('aria-expanded','false')})};
      document.addEventListener('click',closePops);
    }else{
      var g0=GROUPS[0],tabs=document.getElementById('atabs');
      [{id:'',name:'全部',n:items.length}].concat(g0.defs).forEach(function(d){var b=document.createElement('button');b.type='button';b.className='tab';b.setAttribute('data-id',d.id);b.innerHTML=esc(shortArea(d.name))+'<em>'+d.n+'</em>';b.addEventListener('click',function(){setSel('area',d.id,true,true)});tabs.appendChild(b)});
      [GROUPS[1],GROUPS[2]].forEach(function(g){var s=document.createElement('label');s.className='sel';s.innerHTML='<span>'+g.label+'</span><select data-k="'+g.key+'"><option value="">全部</option>'+g.defs.map(function(d){return '<option value="'+d.id+'">'+esc(d.name)+'（'+d.n+'）</option>'}).join('')+'</select>';s.querySelector('select').addEventListener('change',function(){setSel(g.key,this.value,true,true)});fbar.appendChild(s)});
    }
    // 手機篩選面板（兩套共用）
    var fs=document.getElementById('fsheet'),fsBody=document.getElementById('fsBody');
    GROUPS.forEach(function(g){
      var sec=document.createElement('section');sec.innerHTML='<h3>'+g.label+'</h3><div class="fchips"></div>';
      var box=sec.querySelector('.fchips');
      g.defs.forEach(function(d){var b=document.createElement('button');b.type='button';b.className='fchip';b.setAttribute('data-k',g.key);b.setAttribute('data-id',d.id);b.setAttribute('aria-pressed','false');b.innerHTML=esc(d.name)+'<em>'+d.n+'</em>';b.addEventListener('click',function(){setSel(g.key,d.id,b.getAttribute('aria-pressed')!=='true')});box.appendChild(b)});
      fsBody.appendChild(sec);
    });
    var fbtn=document.getElementById('fbtn');
    fbtn.addEventListener('click',function(){fs.classList.add('open');document.body.classList.add('fs-open')});
    closeFsheet=function(){fs.classList.remove('open');document.body.classList.remove('fs-open')};
    document.getElementById('fsX').addEventListener('click',closeFsheet);
    document.getElementById('fsGo').addEventListener('click',closeFsheet);
    document.getElementById('fsClear').addEventListener('click',clearAll);

    var q=document.getElementById('q');q.addEventListener('input',render);
    var sortSel=document.getElementById('sort');
    try{var sv=localStorage.getItem('mapSort');if(sv&&sortSel.querySelector('option[value="'+sv+'"]'))sortSel.value=sv}catch(e){}
    sortSel.addEventListener('change',function(){try{localStorage.setItem('mapSort',sortSel.value)}catch(e){}render()});
    function clearAll(){sel={area:{},age:{},mrt:{}};q.value='';render()}
    Array.prototype.forEach.call(document.querySelectorAll('.js-clear'),function(b){b.addEventListener('click',clearAll)});

    function cmp(k){
      var last=function(v){return v==null?Infinity:v};
      if(k==='mrt')return function(a,b){return last(a.min)-last(b.min)||a.i-b.i};
      if(k==='new')return function(a,b){return last(a.months)-last(b.months)||a.i-b.i};
      if(k==='old')return function(a,b){var va=a.months==null||a.months<0?-Infinity:a.months,vb=b.months==null||b.months<0?-Infinity:b.months;return vb-va||a.i-b.i};
      if(k==='area')return function(a,b){return (areaOrder[a.c.area]||0)-(areaOrder[b.c.area]||0)||last(a.min)-last(b.min)||a.i-b.i};
      return function(a,b){return a.i-b.i};
    }
    var list=document.getElementById('list'),first=true;
    function render(){
      var kw=q.value.trim();
      var shown=items.filter(function(x){return pass(x)&&(!kw||x.c.name.indexOf(kw)>=0||(x.c.road||'').indexOf(kw)>=0||(x.a.name||'').indexOf(kw)>=0||(x.c.zone||'').indexOf(kw)>=0)});
      closeSheet();closeCard();select(null);
      items.forEach(function(x){x.vis=shown.indexOf(x)>=0});
      cluster.clearLayers();cluster.addLayers(shown.map(function(x){return x.m}));
      shown.sort(cmp(sortSel.value));
      var nf=['area','age','mrt'].filter(nSel).length+(kw?1:0);
      Array.prototype.forEach.call(document.querySelectorAll('.js-count'),function(e){e.textContent=shown.length});
      Array.prototype.forEach.call(document.querySelectorAll('.js-total'),function(e){e.textContent=nf?'（全部 '+items.length+' 個）':''});
      Array.prototype.forEach.call(document.querySelectorAll('.js-clear'),function(b){b.hidden=!nf});
      var fb=document.getElementById('fbadge');fb.hidden=!nf;fb.textContent=nf;
      // 同步篩選元件
      GROUPS.forEach(function(g){
        var ids=Object.keys(sel[g.key]),names=g.defs.filter(function(d){return sel[g.key][d.id]}).map(function(d){return shortArea(d.name)});
        Array.prototype.forEach.call(document.querySelectorAll('.dd-v[data-k="'+g.key+'"]'),function(v){v.textContent=!ids.length?'全部':(names.length<=2?names.join('、'):names[0]+' 等 '+names.length+' 項');v.parentNode.classList.toggle('act',!!ids.length)});
        Array.prototype.forEach.call(document.querySelectorAll('input[data-k="'+g.key+'"]'),function(i){i.checked=!!sel[g.key][i.value]});
        Array.prototype.forEach.call(document.querySelectorAll('.fchip[data-k="'+g.key+'"]'),function(b){b.setAttribute('aria-pressed',sel[g.key][b.getAttribute('data-id')]?'true':'false')});
        Array.prototype.forEach.call(document.querySelectorAll('select[data-k="'+g.key+'"]'),function(s){s.value=ids.length===1?ids[0]:'';s.parentNode.classList.toggle('act',!!ids.length)});
        // 各選項在其他條件下還剩幾個
        g.defs.forEach(function(d){var c=items.filter(function(x){return x[g.key]===d.id&&pass(x,g.key)}).length;Array.prototype.forEach.call(document.querySelectorAll('[data-c="'+g.key+':'+d.id+'"]'),function(e){e.textContent=c;e.classList.toggle('zero',!c)})});
      });
      Array.prototype.forEach.call(document.querySelectorAll('#atabs .tab'),function(t){var id=t.getAttribute('data-id'),ids=Object.keys(sel.area);t.setAttribute('aria-pressed',(id===''?!ids.length:(ids.length===1&&sel.area[id]))?'true':'false')});
      list.innerHTML='';
      if(!shown.length)list.innerHTML='<li class="empty">沒有符合條件的社區。<button type="button" class="lnk" onclick="document.querySelector(\'.js-clear\').click()">清除篩選</button></li>';
      shown.forEach(function(x){
        var li=document.createElement('li');li.setAttribute('data-i',x.i);
        var at=ageText(x.c.built),ageB=at?(/^待查/.test(at)?'屋齡待查':'屋齡 '+at):(x.age==='build'?'興建中':'');
        var mb=x.min!=null?'<span class="bd b-'+x.mrt+'">'+esc(mrtStation(x.c.mrt))+' 走 '+x.min+' 分</span>':'<span class="bd b-mna">捷運步行未標示</span>';
        li.innerHTML='<button type="button" class="row"><span class="r-h"><b>'+esc(x.c.name)+'</b>'+(x.c.deck?'':'<span class="tag">簡報製作中</span>')+'</span><span class="r-s">'+esc(x.c.zone||shortArea(x.a.name))+'・'+esc(x.c.road)+'</span><span class="r-b">'+mb+(ageB?'<span class="bd">'+esc(ageB)+'</span>':'')+(x.c.floors?'<span class="bd">'+esc(String(x.c.floors).replace(/／.*/,''))+'</span>':'')+'</span></button>';
        var row=li.firstChild;
        row.addEventListener('click',function(){
          map.setView(x.m.getLatLng(),Math.max(map.getZoom(),PLAN===1?17:16),{animate:false});
          if(narrow())document.getElementById('mapbox').scrollIntoView({behavior:'auto',block:'start'});
          openCard(x);
        });
        row.addEventListener('mouseenter',function(){if(!narrow()&&x!==cur){x.m.getElement()&&x.m.getElement().classList.add('hov')}});
        row.addEventListener('mouseleave',function(){x.m.getElement()&&x.m.getElement().classList.remove('hov')});
        list.appendChild(li);
      });
      if(first&&shown.length){first=false;var core=shown.filter(function(x){return x.c.area!=='jisui'});map.fitBounds(L.latLngBounds((core.length?core:shown).map(function(x){return x.m.getLatLng()})).pad(0.08))}
    }
    render();

    // ── 資料卡
    var card=document.getElementById('card'),cardBody=document.getElementById('cardBody');
    closeCard=function(){if(!card||card.hidden)return;card.hidden=true;document.body.classList.remove('card-open');select(null)};
    if(card)document.getElementById('cardX').addEventListener('click',closeCard);
    map.on('click',function(){closeSheet();closeCard()});
    window.openCard=openCard;
    function openCard(x){
      select(x);
      var li=list.querySelector('li[data-i="'+x.i+'"]');if(li&&!narrow())li.scrollIntoView({block:'nearest'});
      if(narrow()){
        openSheet(cardHtml(x));
        var tb=document.querySelector('.topbar'),r=map.getContainer().getBoundingClientRect(),top=Math.max(r.top,tb?tb.getBoundingClientRect().bottom:0),bottom=Math.min(r.bottom,window.innerHeight-sheet.offsetHeight);
        if(bottom-top>60){var pt=map.latLngToContainerPoint(x.m.getLatLng()),want=(top+bottom)/2-r.top+(PLAN===1?22:0);map.panBy([0,pt.y-want],{animate:false})}
        return;
      }
      cardBody.innerHTML=cardHtml(x);card.hidden=false;document.body.classList.add('card-open');cardBody.scrollTop=0;fillDeals(cardBody);
      // 讓社區點不要被卡片蓋住
      var pt=map.latLngToContainerPoint(x.m.getLatLng()),cw=card.offsetWidth+40,sz=map.getSize();
      if(PLAN===1&&pt.x<cw+170)map.panBy([pt.x-(cw+(sz.x-cw)/2),0],{animate:true});
    }
    function cardHtml(x){
      var c=x.c,a=x.a,at=ageText(c.built),has=window.UNITS&&UNITS.indexOf(c.name)>=0;
      var h='<div class="pop"><div class="p-k">'+esc(c.zone||a.name)+'</div><h3>'+esc(c.name)+'</h3><div class="sub">新北市'+(/區/.test(c.road||'')?'':'板橋區')+esc(c.road)+'</div>';
      h+='<div class="kpi">'+
        '<div><span>捷運步行</span><b>'+(x.min!=null?x.min+' <small>分鐘</small>':'—')+'</b><i>'+esc(mrtStation(c.mrt)||'未標示')+'</i></div>'+
        '<div><span>屋齡</span><b>'+(at&&!/^待查/.test(at)?esc(at.replace(' 年',''))+' <small>年</small>':(x.age==='build'?'<small>興建中</small>':'<small>待查證</small>'))+'</b><i>'+esc(c.built||'')+'完工</i></div>'+
        '<div><span>樓高</span><b>'+esc((/地上(\d+)層/.exec(c.floors||'')||[,'—'])[1])+' <small>層</small></b><i>'+esc(String(c.units||'').slice(0,12))+'</i></div></div>';
      if(c.pros&&c.pros.length)h+='<ul class="good">'+c.pros.map(function(p){return '<li>'+esc(p)+'</li>'}).join('')+'</ul>';
      if(c.cautions&&c.cautions.length)h+='<ul class="warn">'+c.cautions.map(function(p){return '<li>看屋留意：'+esc(p)+'</li>'}).join('')+'</ul>';
      h+='<div class="ctas">';
      if(c.deck)h+='<a class="cta" href="../'+encodeURI(c.deck)+'">看'+esc(c.name)+'社區分析<small>3D 日照・步行地圖・實價表</small></a>';
      h+='<div class="cta2">';
      if(has)h+='<a class="cta ghost" href="../data/units/view.html?n='+encodeURIComponent(c.name)+'" target="_blank" rel="noopener">看每戶成交實價</a>';
      if(window.LAYOUTS&&LAYOUTS[c.name])h+='<a class="cta ghost" href="../data/layout/'+(window.LAYOUT7&&LAYOUT7.indexOf(c.name)>=0?'view-v7.html':'view.html')+'?n='+encodeURIComponent(c.name)+'" target="_blank" rel="noopener">看棟別配置圖</a>';
      h+='</div><a class="cta line" href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">問阿陞：'+esc(c.name)+'有沒有房子在賣？</a></div>';
      var rows=[['完工',c.built],['屋齡',at?(/^待查/.test(at)?at:at+'（依完工年月自動計算）'):''],['樓層',c.floors],['規模',c.units],['結構',c.structure],['捷運',c.mrt],['學區',c.school?c.school+'（以教育局公告為準）':''],['充電',evText(c.ev)]];
      h+='<details class="more"'+(narrow()?'':' open')+'><summary>完整資料</summary><table>';
      rows.forEach(function(r){if(r[1])h+='<tr><th>'+r[0]+'</th><td>'+esc(r[1])+'</td></tr>'});
      if(has)h+='<tr><th>實價登錄</th><td class="u-deals" data-n="'+esc(c.name)+'">讀取中…</td></tr>';
      h+='</table></details>';
      if(c.approx)h+='<div class="note">地圖位置為約略位置，以門牌與現場為準。</div>';
      return h+'</div>';
    }
  }
})();
