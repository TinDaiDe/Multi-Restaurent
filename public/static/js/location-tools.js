/* Leaflet/OSRM maps, address selection and image uploads. No Google dependency. */
class MapConfig {
  static load() {return this.promise ||= App.api.get('/api/v1/common/maps/config').catch(()=>({provider:'osm'}));}
  static point(p) {
    const lat=Number(typeof p?.lat==='function'?p.lat():p?.latitude??p?.lat);
    const lng=Number(typeof p?.lng==='function'?p.lng():p?.longitude??p?.lng);
    if(!Number.isFinite(lat)||!Number.isFinite(lng)||Math.abs(lat)>90||Math.abs(lng)>180)return null;
    return {latitude:lat,longitude:lng};
  }
}
class MapCanvas {
  constructor(container,{center,zoom=14,onSelect}={}) {
    this.container=container;this.markers=new Map();this.center=center||{latitude:10.778921,longitude:106.691405};this.zoom=zoom;this.onSelect=onSelect;
    this.ready=this.init();container._appMap=this;
  }
  async init() {
    await MapConfig.load();if(!this.container.isConnected)return;
    if(!window.L)throw new Error('Không tải được bản đồ. Bạn vẫn có thể dùng vị trí thiết bị.');
    this.engine='osm';this.map=L.map(this.container,{scrollWheelZoom:true,touchZoom:true,zoomAnimation:false,fadeAnimation:false})
      .setView([this.center.latitude,this.center.longitude],this.zoom);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap contributors'}).addTo(this.map);
    if(this.onSelect)this.map.on('click',e=>this.onSelect(MapConfig.point(e.latlng)));
    this.observer=new ResizeObserver(()=>this.resize());this.observer.observe(this.container);
  }
  marker(key,point,label,draggable=false) {
    const p=MapConfig.point(point);if(!p||!this.map)return;
    let marker=this.markers.get(key);
    if(!marker){
      const symbol=key==='driver'?'<path d="M12 3l7 18-7-4-7 4z"/>':key==='pickup'?'<path d="M3 10l2-6h14l2 6M4 10v10h16V10M9 20v-7h6v7M3 10h18"/>':'<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1114 0z"/><circle cx="12" cy="10" r="2"/>';
      marker=L.marker([p.latitude,p.longitude],{draggable,title:label,icon:L.divIcon({className:'app-map-marker',html:`<span class="map-symbol map-symbol-${key==='driver'?'driver':key==='pickup'?'store':'place'}"><svg viewBox="0 0 24 24" aria-hidden="true">${symbol}</svg></span>`,iconSize:[40,40],iconAnchor:[20,20]})}).addTo(this.map);
      const tooltip=document.createElement('span');tooltip.textContent=label;marker.bindTooltip(tooltip,{direction:'top',offset:[0,-20]});
      if(draggable)marker.on('dragend',()=>this.onSelect?.(MapConfig.point(marker.getLatLng())));
      this.markers.set(key,marker);
    }else marker.setLatLng([p.latitude,p.longitude]);
  }
  retain(keys){for(const [key,m] of this.markers)if(!keys.includes(key)){m.remove();this.markers.delete(key);}}
  fit(points){const pts=points.map(p=>MapConfig.point(p)).filter(Boolean);if(pts.length&&this.map)this.map.fitBounds(pts.map(p=>[p.latitude,p.longitude]),{padding:[40,40],maxZoom:17,animate:false});}
  pan(p,zoom=16){this.map?.setView([p.latitude,p.longitude],zoom,{animate:false});}
  polyline(points){this.clearRoute();if(this.map&&points?.length){this.routeHalo=L.polyline(points,{color:'#fff',weight:9,opacity:.95}).addTo(this.map);this.routeLine=L.polyline(points,{color:'#167c55',weight:5,opacity:1}).addTo(this.map);}}
  clearRoute(){this.routeHalo?.remove();this.routeHalo=null;this.routeLine?.remove();this.routeLine=null;}
  resize(){if(!this.map)return;const center=this.map.getCenter(),zoom=this.map.getZoom();this.map.invalidateSize({pan:false});this.map.setView(center,zoom,{animate:false});}
  destroy(){this.observer?.disconnect();this.retain([]);this.clearRoute();this.map?.stop();this.map?.remove();this.map=null;}
}
class LocationPicker {
  constructor(root,{address,latitude,longitude,center,onChange}={}) {
    this.root=root;this.address=address;this.latitude=latitude;this.longitude=longitude;this.onChange=onChange;this.center=center;
    this.acceptedAddress=address.value;
    root.innerHTML='<div class="app-actions"><button type="button" data-location-search>Tìm địa chỉ</button><button type="button" data-location-map>Chọn trên bản đồ</button><button type="button" data-location-gps>Dùng vị trí hiện tại</button></div><p data-location-state class="app-muted" aria-live="polite"></p>';
    root.querySelector('[data-location-map]').onclick=()=>this.open(false);
    root.querySelector('[data-location-search]').onclick=()=>this.open(true);
    root.querySelector('[data-location-gps]').onclick=e=>View.run(e.currentTarget,()=>this.gps());
    address.addEventListener('input',()=>{if(address.value!==this.acceptedAddress){latitude.value=longitude.value='';this.status();}});
    this.status();
  }
  point(){return this.latitude.value!==''&&this.longitude.value!==''?MapConfig.point({latitude:this.latitude.value,longitude:this.longitude.value}):null;}
  status(){this.root.querySelector('[data-location-state]').textContent=this.point()?'Đã chọn vị trí nhận hàng trên bản đồ.':'Chọn kết quả địa chỉ, ghim trên bản đồ hoặc dùng GPS để xác định vị trí.';}
  set(p,address,notify=true) {
    this.latitude.value=p.latitude;this.longitude.value=p.longitude;
    if(address)this.address.value=address;
    this.acceptedAddress=this.address.value;this.status();
    if(notify){this.root.dispatchEvent(new Event('input',{bubbles:true}));this.onChange?.();}
  }
  require(){const p=this.point();if(!p)throw new Error('Hãy chọn địa điểm trên bản đồ hoặc dùng vị trí hiện tại.');return p;}
  async gps() {
    if(!navigator.geolocation)throw new Error('Trình duyệt chưa hỗ trợ định vị. Hãy chọn trên bản đồ.');
    const pos=await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,timeout:15000,maximumAge:10000}));
    const p={latitude:pos.coords.latitude,longitude:pos.coords.longitude};
    let label=this.address.value;
    try{const r=await App.api.get('/api/v1/common/maps/reverse?'+new URLSearchParams(p));label=r.items[0]?.address||label;}catch{}
    this.set(p,label);View.toast('Đã lấy vị trí. Kiểm tra tên địa chỉ và ghi chú điểm giao.');
  }
  async open(search) {
    const dialog=View.dialog('Chọn địa điểm',`<div class="app-row" data-place-search><input data-place-query class="app-input" aria-label="Tìm địa chỉ" placeholder="Nhập tên đường, địa điểm, quận…" value="${View.escape(this.address.value)}"><button type="button" data-place-find>Tìm địa chỉ</button></div><div data-place-results class="place-results"></div><p data-place-state aria-live="polite">Bấm bản đồ hoặc kéo ghim để chọn điểm chính xác.</p><div data-place-map class="location-map"></div><p class="app-muted">© OpenStreetMap contributors / Photon. Dịch vụ tìm kiếm địa chỉ có thể chưa có đủ số nhà; bạn có thể ghim điểm chính xác.</p><button type="button" data-place-confirm class="app-primary">Dùng địa điểm này</button>`);
    dialog.classList.add('location-dialog');
    let draft=this.point(),draftAddress=this.address.value,reverseGen=0;
    const state=dialog.querySelector('[data-place-state]');
    const canvas=new MapCanvas(dialog.querySelector('[data-place-map]'),{center:draft||this.center,onSelect:async p=>{
      if(!p)return;draft=p;draftAddress='';const gen=++reverseGen;canvas.marker('pick',p,'Vị trí đã chọn',true);state.textContent='Đã ghim vị trí. Đang tìm tên địa chỉ…';
      try {
        const r=await App.api.get('/api/v1/common/maps/reverse?'+new URLSearchParams(p));if(gen===reverseGen)draftAddress=r.items[0]?.address||'';
      } catch{}
      if(gen===reverseGen)state.textContent=draftAddress||'Đã chọn điểm. Bạn có thể bổ sung tên địa chỉ sau khi xác nhận.';
    }});
    const choose=(p,label)=>{reverseGen++;draft=p;draftAddress=label;canvas.marker('pick',p,'Vị trí đã chọn',true);canvas.pan(p);state.textContent=label;};
    const find=async()=>{
      const query=dialog.querySelector('[data-place-query]').value.trim();if(query.length<3)throw new Error('Nhập ít nhất 3 ký tự để tìm địa chỉ.');
      const p=canvas.center;
      const url='/api/v1/common/maps/search?'+new URLSearchParams({q:query,latitude:p.latitude,longitude:p.longitude});
      state.textContent='Đang tìm địa chỉ…';
      let r;
      try{r=await App.api.get(url);}catch(e){if(e.status!==429)throw e;await new Promise(resolve=>setTimeout(resolve,1100));r=await App.api.get(url);}
      const box=dialog.querySelector('[data-place-results]');box.innerHTML=r.items.map((x,i)=>`<button type="button" data-place-result="${i}">${View.escape(x.address)}</button>`).join('')||'<p>Chưa tìm thấy địa chỉ. Hãy thêm quận/tỉnh hoặc ghim trực tiếp trên bản đồ.</p>';
      box.onclick=e=>{const b=e.target.closest('[data-place-result]');if(b){const p=r.items[Number(b.dataset.placeResult)];choose(p,p.address);}};
    };
    dialog.querySelector('[data-place-find]').onclick=e=>View.run(e.currentTarget,find);
    dialog.querySelector('[data-place-query]').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();View.run(null,find);}};
    dialog.querySelector('[data-place-confirm]').onclick=()=>{if(!draft){View.toast('Hãy chọn một điểm trên bản đồ.');return;}this.set(draft,draftAddress||this.address.value);dialog.close();};
    dialog.addEventListener('close',()=>canvas.destroy(),{once:true});
    try{
      await canvas.ready;
      if(!dialog.open)return;
      if(draft)canvas.marker('pick',draft,'Vị trí đã chọn',true);
      if(search&&this.address.value.trim().length>=3)await View.run(null,find);
    }catch(e){state.textContent=e.message;}
  }
}
class ImageUploader {
  constructor(root,target,category='dish') {
    this.target=target;this.error=null;this.pending=null;
    root.innerHTML=`<div class="app-upload-box"><span class="app-upload-label">Chọn ảnh từ thiết bị</span><label class="app-upload-control"><input type="file" data-upload-file class="sr-only" accept="image/jpeg,image/png,image/webp"><span class="app-upload-btn">Chọn tệp ảnh…</span><span class="app-upload-name" data-upload-name>Chưa chọn tệp</span></label><p class="app-muted">JPEG, PNG hoặc WebP; tối đa 5 MiB.</p></div><div data-upload-preview>${target.value?App.ui.foodImage(target.value,'Ảnh hiện tại','upload-preview'):''}</div><p data-upload-status aria-live="polite"></p>`;
    const input=root.querySelector('[data-upload-file]'),status=root.querySelector('[data-upload-status]'),nameEl=root.querySelector('[data-upload-name]');
    input.onchange=()=>{
      const file=input.files[0];if(!file)return;
      nameEl.textContent=file.name;
      this.error=null;
      if(file.size>5*1024*1024){this.error=new Error('Ảnh tối đa 5 MiB.');status.textContent=this.error.message;input.value='';nameEl.textContent='Chưa chọn tệp';return;}
      input.disabled=true;status.textContent='Đang tải ảnh…';
      this.pending=(async()=>{try{
        const body=new FormData();body.append('file',file);body.append('category',category);
        const result=await App.api.post('/api/v1/common/upload',body);target.value=result.url;
        root.querySelector('[data-upload-preview]').innerHTML=App.ui.foodImage(result.url,'Ảnh đã tải lên','upload-preview');status.textContent='Ảnh đã tải lên. Bấm Lưu để cập nhật.';
      }catch(e){this.error=e;status.textContent=e.message;}finally{input.disabled=false;}})();
    };
  }
  async ensureUploaded(){await this.pending;if(this.error)throw this.error;}
}
App.MapConfig=MapConfig;App.MapCanvas=MapCanvas;App.LocationPicker=LocationPicker;App.ImageUploader=ImageUploader;
