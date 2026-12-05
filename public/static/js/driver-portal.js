/* One persistent driver workspace: offers 30%, selected route/trip 70%. */
class DriverPortal {
  constructor(root) {
    this.root=root;this.view=root.dataset.driverView;this.page=1;this.from='';this.to='';
    this.trip=null;this.offers=[];this.selectedOfferId=null;this.latest=null;this.mutationEpoch=0;
  }
  async init() {
    if(!View.requireLogin(this.root,'DRIVER'))return;
    try {
      [this.config,this.state]=await Promise.all([App.api.get('/api/v1/driver/dispatch-config'),App.api.get('/api/v1/driver/orders/current')]);
      this.toggle=document.getElementById('driverOnlineToggle');this.toggle.checked=this.state.driver.is_online;
      this.toggle.onchange=()=>View.run(null,async()=>{
        const online=this.toggle.checked;this.toggle.disabled=true;
        try{await this.action(()=>App.api.patch('/api/v1/driver/status',{is_online:online}));View.toast(online?'Đã bật nhận cuốc.':'Đã tắt nhận cuốc mới.');}
        catch(e){this.toggle.checked=!online;throw e;}finally{this.toggle.disabled=false;}
      });
      if(this.view==='earnings')await this.earnings();
      else {
        document.body.classList.add('driver-dispatch-mode');
        await this.buildLiveShell();this.applySnapshot(this.state);this.startGps();
        const refresh=()=>this.refresh().catch(e=>View.toast(e.message));
        this.timer=setInterval(()=>{if(this.socketStatus==='LIVE')refresh();},30000);
        this.clock=setInterval(()=>this.tickOffers(),1000);
        this.socket=window.LaBepGPS?.createResilientSocket({wsPath:'/ws/driver/live',token:()=>App.api.token,pollFn:refresh,
          onStatusChange:status=>{this.socketStatus=status;this.root.querySelector('[data-live-status]').textContent=status==='LIVE'?'Trực tuyến • cập nhật qua WebSocket':'Đang kết nối lại • lấy trạng thái dự phòng mỗi 5 giây';},
          onMessage:d=>{if(d.event==='NEW_OFFER'&&!this.trip&&!this.state.driver.is_busy){this.setOffers(d.offers||[]);this.renderSelection();this.drawMap();}if(['CONNECTED','TRIP_UPDATED'].includes(d.event))refresh();}
        });
      }
      window.addEventListener('pagehide',()=>{this.socket?.close();clearInterval(this.timer);clearInterval(this.clock);clearInterval(this.gpsTimer);if(this.watch!==undefined)navigator.geolocation?.clearWatch(this.watch);this.map?.destroy();},{once:true});
    }catch(e){View.error(this.root,e);}
  }
  async action(fn) {
    if(this.mutating)throw new Error('Đang xử lý thao tác trước, vui lòng đợi.');
    this.mutating=true;this.mutationEpoch++;
    try{return await fn();}
    finally{this.mutating=false;this.mutationEpoch++;if(this.view!=='earnings')await this.refresh();}
  }
  async refresh() {
    if(this.mutating){this.refreshQueued=true;return;}
    if(this.refreshPromise){this.refreshQueued=true;return this.refreshPromise;}
    this.refreshPromise=(async()=>{
      do{
        this.refreshQueued=false;const epoch=this.mutationEpoch;
        const state=await App.api.get('/api/v1/driver/orders/current');
        if(epoch===this.mutationEpoch&&!this.mutating)this.applySnapshot(state);
        else this.refreshQueued=true;
      }while(this.refreshQueued&&!this.mutating);
    })();
    try{await this.refreshPromise;}finally{this.refreshPromise=null;}
  }
  applySnapshot(state) {
    const previous=this.trip;
    this.state=state;this.trip=state.trip;this.toggle.checked=state.driver.is_online;
    const w=state.driver;
    this.root.querySelector('[data-wallet]').textContent=`Ví khả dụng ${View.money(w.wallet_available_balance)} • Giữ chỗ COD ${View.money(w.wallet_locked_balance)}${w.is_locked_for_dispatch?' • Quyền nhận COD đang khóa':''}`;
    const issues=w.assignment_issues||[],box=this.root.querySelector('[data-dispatch-warning]');
    box.hidden=!issues.length;box.textContent=issues.length?'Cần kiểm tra phân công: '+issues.map(i=>`${i.order_code}: ${i.reason}`).join(' ')+' Vui lòng liên hệ quản trị viên; hệ thống tạm dừng nhận cuốc mới.':'';
    if(previous&&!this.trip)this.selectedOfferId=null;
    this.setOffers(this.trip||w.is_busy?[]:state.offers||[]);
    this.renderSelection();this.drawMap();
  }
  async buildLiveShell() {
    const isActiveView = this.view === 'active';
    const headingTitle = isActiveView ? 'Chuyến đang giao' : 'Bảng nhận cuốc';
    this.root.innerHTML=`<div class="driver-console ${isActiveView ? 'is-active-view' : ''}"><header class="driver-console-heading"><div><span class="portal-overline">KHÔNG GIAN TÀI XẾ</span><h1>${headingTitle}</h1></div><div class="driver-console-meta"><p data-wallet></p><p data-live-status class="app-muted" aria-live="polite">Đang kết nối trực tuyến…</p></div></header><p data-driver-notice class="driver-notice" role="status" hidden></p><div class="driver-dispatch-grid"><aside class="driver-offer-pane" aria-label="Danh sách cuốc có thể nhận" ${isActiveView ? 'hidden' : ''}><div class="driver-pane-heading"><h2>Cuốc có thể nhận</h2><span data-offer-count class="driver-count">0</span></div><p data-offer-context class="app-muted">Chọn một cuốc để xem điểm lấy, điểm giao và tiền cước.</p><div data-dispatch-warning class="driver-assignment-warning" role="alert" hidden></div><div data-offers></div></aside><section class="driver-trip-pane" aria-label="Bản đồ và chi tiết cuốc"><div data-route-summary></div><section class="live-map-shell"><div class="map-toolbar"><button type="button" data-map-fit>Xem toàn tuyến</button><button type="button" data-map-locate>Về vị trí của tôi</button><button type="button" data-map-expand aria-pressed="false">Phóng to bản đồ</button><button type="button" data-map-gps>Lấy lại GPS</button><button type="button" data-route-retry>Tải lại tuyến</button></div><div id="driverLiveMap" class="live-map"></div><p data-route-status aria-live="polite">Chọn một cuốc để xem tuyến đường.</p></section><div class="driver-gps-line" data-gps>Đang chờ vị trí thiết bị. Cho phép GPS để nhận cuốc gần bạn.</div><div data-live></div></section></div></div>`;
    this.map=new App.MapCanvas(this.root.querySelector('#driverLiveMap'));await this.map.ready;
    const shell=this.root.querySelector('.live-map-shell'),expand=this.root.querySelector('[data-map-expand]');
    const resize=()=>{const open=shell.classList.toggle('is-expanded');expand.textContent=open?'Thu nhỏ bản đồ':'Phóng to bản đồ';expand.setAttribute('aria-pressed',String(open));setTimeout(()=>this.map.resize(),0);};
    expand.onclick=resize;
    const escape=e=>{if(e.key==='Escape'&&shell.classList.contains('is-expanded'))resize();};
    window.addEventListener('keydown',escape);window.addEventListener('pagehide',()=>window.removeEventListener('keydown',escape),{once:true});
    this.root.querySelector('[data-route-retry]').onclick=()=>{this.routeKey=null;this.routeAt=0;this.lastRouteTarget=null;this.drawMap();};
    this.root.querySelector('[data-map-fit]').onclick=()=>this.map.fit(this.mapPoints||[]);
    this.root.querySelector('[data-map-locate]').onclick=()=>{const p=App.MapConfig.point(this.state.driver);if(p)this.map.pan(p);else View.toast('Chưa có GPS. Bấm Lấy lại GPS và cho phép định vị.');};
    this.root.querySelector('[data-map-gps]').onclick=e=>View.run(e.currentTarget,()=>this.locateOnce());
    this.root.querySelector('[data-offers]').onclick=e=>{
      const preview=e.target.closest('[data-preview]'),action=e.target.closest('[data-order]');
      if(action)View.run(action,()=>this.respond(action.dataset.order,action.dataset.action));
      else if(preview){this.selectedOfferId=Number(preview.dataset.preview);this.renderOffers();this.renderSelection();this.drawMap();}
    };
    this.root.querySelector('[data-live]').onclick=e=>{
      const b=e.target.closest('button');if(!b)return;
      View.run(b,async()=>{
        const t=this.displayTrip();if(!t)return;
        if(b.dataset.focusTarget){this.map.fit([t[b.dataset.focusTarget]]);return;}
        if(!this.trip)return;
        if(b.dataset.step)await this.action(()=>App.api.patch(`/api/v1/driver/orders/${t.order_id}/step`,{step:b.dataset.step}));
        else if(b.hasAttribute('data-complete'))this.completeDialog(t);
        else if(b.hasAttribute('data-release'))this.releaseDialog(t);
        else if(b.hasAttribute('data-fail'))this.failDialog(t);
      });
    };
  }
  setOffers(offers) {
    this.offers=offers.filter(o=>new Date(o.expires_at).getTime()>Date.now());
    if(!this.offers.some(o=>o.order_id===this.selectedOfferId))this.selectedOfferId=this.offers[0]?.order_id??null;
    this.renderOffers();
  }
  tickOffers() {
    const fresh=this.offers.filter(o=>new Date(o.expires_at).getTime()>Date.now());
    if(fresh.length!==this.offers.length){this.setOffers(fresh);this.renderSelection();this.drawMap();}
    this.root.querySelectorAll('[data-offer-expiry]').forEach(el=>el.textContent=Math.max(0,Math.ceil((new Date(el.dataset.offerExpiry).getTime()-Date.now())/1000))+' giây');
  }
  codLabel(t) {return t.payment_method==='COD'&&t.payment_status==='UNPAID'?View.money(t.cod_amount_due??t.cod_amount):'Đã thanh toán • không thu thêm';}
  renderOffers() {
    const box=this.root.querySelector('[data-offers]'),scroll=this.root.querySelector('.driver-offer-pane').scrollTop;
    this.root.querySelector('[data-offer-count]').textContent=String(this.offers.length);
    this.root.querySelector('[data-offer-context]').textContent=this.trip?'Bạn đang thực hiện một cuốc. Hoàn tất chuyến trước khi nhận cuốc tiếp theo.':'Chọn một cuốc để xem tuyến đường. Chỉ nhận chuyến khi bấm Nhận cuốc.';
    let html;
    if(this.trip)html=`<article class="driver-offer-card is-selected" data-current-card><span class="driver-state-pill">ĐANG THỰC HIỆN</span><h3>${View.escape(this.trip.order_code)}</h3><p>${View.escape(this.trip.pickup.name)}</p><p>${View.escape(this.trip.dropoff.address)}</p><strong>${View.money(this.trip.estimated_net_earning)} <small>thu nhập dự kiến</small></strong><p>${View.escape(View.label(this.trip.step))}</p></article>`;
    else html=this.offers.map(o=>`<article class="driver-offer-card ${o.order_id===this.selectedOfferId?'is-selected':''}" data-offer-card="${o.order_id}"><button type="button" class="driver-offer-select" data-preview="${o.order_id}" aria-pressed="${o.order_id===this.selectedOfferId}"><span class="driver-offer-top"><b>${View.escape(o.order_code)}</b><span data-offer-expiry="${View.escape(o.expires_at)}"></span></span><h3>${View.escape(o.restaurant_name)}</h3><p class="driver-offer-address">${View.escape(o.pickup_address)}</p><p class="driver-offer-dropoff">→ ${View.escape(o.delivery_address)}</p><span class="driver-offer-distance">Đến quán ${this.km(o.distance_to_pickup_km)} · Giao ${this.km(o.delivery_distance_km)}</span><strong class="driver-offer-income">${View.money(o.estimated_net_earning)} <small>thu nhập dự kiến</small></strong><span class="driver-offer-payment">${this.codLabel(o)}</span></button><div class="driver-offer-actions"><button type="button" data-order="${o.order_id}" data-action="ACCEPT" class="app-primary">Nhận cuốc</button><button type="button" data-order="${o.order_id}" data-action="DECLINE" class="app-danger-soft">Từ chối</button></div></article>`).join('')||`<div class="driver-empty-state"><span aria-hidden="true">⌖</span><h3>${this.state.driver.is_busy?'Phân công cần kiểm tra':'Chưa có lời mời hợp lệ'}</h3><p>${this.state.driver.is_busy?'Xem thông báo phân công bên trên.':this.toggle.checked?'Giữ bật GPS để nhận lời mời gần bạn.':'Bật Sẵn sàng nhận cuốc và cho phép định vị.'}</p></div>`;
    if(this.offerMarkup!==html){box.innerHTML=html;this.offerMarkup=html;}
    this.root.querySelector('.driver-offer-pane').scrollTop=scroll;
    this.root.querySelectorAll('[data-offer-expiry]').forEach(el=>el.textContent=Math.max(0,Math.ceil((new Date(el.dataset.offerExpiry).getTime()-Date.now())/1000))+' giây');
  }
  displayTrip() {
    if(this.trip)return this.trip;
    if(this.view==='active')return null;
    const o=this.offers.find(x=>x.order_id===this.selectedOfferId);if(!o)return null;
    return {...o,preview:true,pickup:{name:o.restaurant_name,address:o.pickup_address,latitude:o.pickup_latitude,longitude:o.pickup_longitude},dropoff:{address:o.delivery_address,latitude:o.dropoff_latitude,longitude:o.dropoff_longitude},cod_amount_due:o.cod_amount};
  }
  km(value){return value==null?'Chưa có GPS':Number(value).toLocaleString('vi-VN',{maximumFractionDigits:2})+' km';}
  renderSelection() {
    const t=this.displayTrip(),box=this.root.querySelector('[data-live]');
    const signature=JSON.stringify({view:this.view,t});if(this.selectionMarkup===signature)return;this.selectionMarkup=signature;
    this.root.querySelector('[data-route-summary]').innerHTML=t?`<div class="driver-fare-grid"><section><span>Quán → khách</span><b data-delivery-distance>${this.km(t.delivery_distance_km)}</b><small>Quãng đường lưu theo đơn (ước tính)</small></section><section><span>Cước giao hàng</span><b>${View.money(t.delivery_fee)}</b><small>Đã chốt theo đơn</small></section><section><span>Thu tại khách</span><b class="driver-cod-label">${this.codLabel(t)}</b><small>${View.escape(View.label(t.payment_method))}</small></section><section class="driver-net"><span>Thu nhập dự kiến</span><b>${View.money(t.estimated_net_earning)}</b><small>Sau hoa hồng, gồm thưởng</small></section></div>`:'';
    if(!t){
      box.innerHTML=this.view==='active'
        ?'<div class="driver-empty-detail"><h2>Hiện chưa có chuyến đang giao</h2><p>Khi bạn nhận một cuốc từ bảng điều phối, lộ trình lấy món và giao khách sẽ hiển thị tại đây.</p><div class="app-actions" style="justify-content:center;margin-top:14px;"><a href="/driver/order-board" class="app-button app-primary">Về bảng nhận cuốc</a></div></div>'
        :'<div class="driver-empty-detail"><h2>Chọn cuốc để xem hành trình</h2><p>Điểm lấy món, điểm giao, số km và tiền cước sẽ hiện ở đây.</p></div>';
      return;
    }
    const ready=['READY_FOR_PICKUP','WAITING_FOR_DRIVER'].includes(t.internal_status);
    box.innerHTML=`<article class="driver-trip-detail" data-selected-order="${t.order_id}"><header class="driver-trip-heading"><div><span class="driver-state-pill">${t.preview?'XEM TRƯỚC • CHƯA NHẬN':'CHUYẾN ĐANG THỰC HIỆN'}</span><h2>${View.escape(t.order_code)}</h2></div><span>${t.preview?'Chọn Nhận cuốc ở danh sách để bắt đầu':View.escape(View.label(t.step))}</span></header><div class="driver-address-grid"><section class="driver-address-card"><span class="driver-address-label">01 · ĐIỂM LẤY MÓN</span><h3>${View.escape(t.pickup.name)}</h3><p>${View.escape(t.pickup.address)}</p><div class="app-row"><button type="button" data-focus-target="pickup">Xem điểm lấy món</button>${t.pickup.phone?`<a href="tel:${View.escape(t.pickup.phone)}">Gọi quán</a>`:''}</div></section><section class="driver-address-card"><span class="driver-address-label">02 · ĐIỂM GIAO HÀNG</span>${t.dropoff.customer_name?`<h3>${View.escape(t.dropoff.customer_name)}</h3>`:''}<p>${View.escape(t.dropoff.address)}</p><div class="app-row"><button type="button" data-focus-target="dropoff">Xem điểm giao</button>${t.dropoff.phone?`<a href="tel:${View.escape(t.dropoff.phone)}">Gọi khách</a>`:''}</div></section></div><details class="driver-fare-breakdown"><summary>Chi tiết tiền cước và thu nhập</summary><p>Cước ${View.money(t.delivery_fee)} − hoa hồng ${View.money(t.platform_commission)} + thưởng ${View.money(t.driver_bonus)} = <strong>${View.money(t.estimated_net_earning)}</strong></p><p class="app-muted">Tuyến đường và thời gian OSRM mang tính tham khảo; không tự thay đổi cước của đơn.</p></details>${t.preview?`<p class="app-muted">Tài xế → quán: ${this.km(t.distance_to_pickup_km)} (khoảng cách địa lý).</p>`:`<section class="driver-order-items"><h3>Món cần giao</h3>${t.items.map(i=>`<p>${i.quantity} × ${View.escape(i.name)} ${i.note?'• '+View.escape(i.note):''}</p>`).join('')}${t.dropoff.note?`<p><strong>Ghi chú:</strong> ${View.escape(t.dropoff.note)}</p>`:''}</section><div class="driver-step-actions">${t.step==='ASSIGNED'?'<button type="button" class="app-primary" data-step="ARRIVED_AT_STORE">Đã tới quán</button><button type="button" class="app-danger-soft" data-release>Nhả cuốc</button>':t.step==='ARRIVED_AT_STORE'?`<button type="button" class="app-primary" data-step="PICKED_UP" ${ready?'':'disabled'}>Đã lấy món</button><button type="button" class="app-danger-soft" data-release>Nhả cuốc</button>${ready?'':'<span>Đang chờ quán báo món sẵn sàng.</span>'}`:t.step==='PICKED_UP'?'<button type="button" class="app-primary" data-complete>Xác nhận giao thành công</button><button type="button" class="app-danger-soft" data-fail>Báo giao thất bại</button>':''}</div>`}</article>`;
  }
  async respond(orderId,action) {
    if(this.mutating)return;
    if(this.trip||this.state.driver.is_busy)throw new Error('Hoàn tất chuyến hiện tại trước khi nhận cuốc mới.');
    const offer=this.offers.find(o=>o.order_id===Number(orderId));
    if(!offer||new Date(offer.expires_at).getTime()<=Date.now()){await this.refresh();throw new Error('Lời mời đã hết hạn. Hãy chọn cuốc còn hiệu lực.');}
    await this.action(()=>App.api.post(`/api/v1/driver/orders/${orderId}/response`,{action}));
    if(action==='ACCEPT'){this.root.querySelector('[data-driver-notice]').hidden=true;history.replaceState(null,'','/driver/delivery-active');App.ui.syncAccount();View.toast('Đã nhận cuốc. Điểm lấy và điểm giao ở bên phải.');}
    else View.toast('Đã từ chối cuốc.');
  }
  completeDialog(t) {
    const dialog=View.dialog('Xác nhận giao thành công',`<p>${View.escape(t.order_code)} • ${this.codLabel(t)}</p><form>${t.cod_amount_due>0?'<label class="app-option"><input type="checkbox" name="cod_collected" required> Tôi đã thu đủ tiền COD</label>':''}<div class="app-field"><span>Ảnh giao hàng ${t.payment_method==='COD'?'(tùy chọn)':'(bắt buộc)'}</span>${View.uploadControl({name:'proof',accept:'image/jpeg,image/png,image/webp',required:t.payment_method!=='COD'})}</div><button type="submit">Hoàn tất giao hàng</button></form>`);
    View.wireUploadControls(dialog);
    dialog.querySelector('form').onsubmit=e=>{e.preventDefault();const f=e.currentTarget;View.run(e.submitter,async()=>{
      const fd=new FormData();fd.append('cod_collected',f.elements.cod_collected?.checked?'true':'false');if(f.elements.proof.files[0])fd.append('proof',f.elements.proof.files[0]);
      await this.action(()=>App.api.post(`/api/v1/driver/orders/${t.order_id}/complete`,fd));dialog.close();
      history.replaceState(null,'','/driver/order-board');App.ui.syncAccount();
      const notice=this.root.querySelector('[data-driver-notice]');notice.hidden=false;notice.textContent=`Đã hoàn tất ${t.order_code} và cập nhật ví. Bạn có thể chọn cuốc mới; hệ thống không tự nhận chuyến tiếp theo.`;
      View.toast('Đã hoàn tất giao hàng và cập nhật ví.');
      await this.sendGps();await this.refresh();
    });};
  }
  releaseDialog(t) {
    const dialog=View.dialog('Nhả cuốc giao hàng',`<p>${View.escape(t.order_code)} • ${View.escape(t.pickup.name)}</p><p class="app-muted">Chỉ nhả cuốc khi bạn chưa lấy món và gặp sự cố bất khả kháng. Đơn sẽ được điều phối lại cho tài xế khác.</p><form>${View.field('Lý do nhả cuốc','reason','','text','minlength="3" maxlength="255" placeholder="Ví dụ: Xe hỏng, quá tải, quán quá đông..." required')}<div class="app-dialog-actions"><button type="button" data-close-dialog>Hủy</button><button type="submit" class="app-danger-soft">Xác nhận nhả cuốc</button></div></form>`);
    dialog.querySelector('[data-close-dialog]').onclick=()=>dialog.close();
    dialog.querySelector('form').onsubmit=e=>{e.preventDefault();const reason=e.currentTarget.elements.reason.value.trim();View.run(e.submitter,async()=>{
      await this.action(()=>App.api.post(`/api/v1/driver/orders/${t.order_id}/release`,{reason}));
      dialog.close();
      history.replaceState(null,'','/driver/order-board');App.ui.syncAccount();
      const notice=this.root.querySelector('[data-driver-notice]');notice.hidden=false;notice.textContent=`Đã nhả cuốc ${t.order_code}. Đơn đã được trả về hàng đợi điều phối.`;
      View.toast('Đã nhả cuốc thành công.');
      await this.refresh();
    });};
  }
  failDialog(t) {
    const dialog=View.dialog('Báo giao thất bại',`<p>${View.escape(t.order_code)} • ${View.escape(t.dropoff.address)}</p><form>${View.field('Lý do giao thất bại','reason','','text','minlength="3" maxlength="255" placeholder="Ví dụ: Khách không nghe máy sau 3 lần gọi, sai địa chỉ..." required')}<div class="app-field"><span>Ảnh minh chứng tại điểm giao (tùy chọn)</span>${View.uploadControl({name:'proof',accept:'image/jpeg,image/png,image/webp'})}</div><div class="app-dialog-actions"><button type="button" data-close-dialog>Hủy</button><button type="submit" class="app-danger-soft">Xác nhận giao thất bại</button></div></form>`);
    View.wireUploadControls(dialog);
    dialog.querySelector('[data-close-dialog]').onclick=()=>dialog.close();
    dialog.querySelector('form').onsubmit=e=>{e.preventDefault();const f=e.currentTarget;View.run(e.submitter,async()=>{
      const fd=new FormData();fd.append('reason',f.elements.reason.value.trim());if(f.elements.proof?.files[0])fd.append('proof',f.elements.proof.files[0]);
      await this.action(()=>App.api.post(`/api/v1/driver/orders/${t.order_id}/fail`,fd));
      dialog.close();
      history.replaceState(null,'','/driver/order-board');App.ui.syncAccount();
      const notice=this.root.querySelector('[data-driver-notice]');notice.hidden=false;notice.textContent=`Đã ghi nhận giao thất bại cho đơn ${t.order_code}.`;
      View.toast('Đã gửi báo cáo giao thất bại.');
      await this.refresh();
    });};
  }
  geoErrorMessage(err) {
    const code=err?.code;
    if(code===1)return 'Bạn đã từ chối quyền truy cập vị trí. Hãy bật định vị (GPS) trong cài đặt trình duyệt.';
    if(code===2)return 'Không thể xác định vị trí hiện tại. Hãy kiểm tra tín hiệu GPS hoặc kết nối mạng.';
    if(code===3)return 'Hết thời gian chờ lấy vị trí GPS. Vui lòng thử lại.';
    return 'Không lấy được vị trí GPS. Vui lòng kiểm tra quyền định vị trên thiết bị.';
  }
  recordPosition(p) {
    this.latest={latitude:p.coords.latitude,longitude:p.coords.longitude,heading:p.coords.heading,speed_kmh:p.coords.speed==null?null:Math.min(300,p.coords.speed*3.6),accuracy_m:Math.min(5000,p.coords.accuracy)};
    this.latestAt=Date.now();this.root.querySelector('[data-gps]').textContent=`Vị trí thiết bị đã cập nhật • độ chính xác khoảng ${Math.round(p.coords.accuracy)} m`;
    if(!this.lastSent)this.sendGps();
  }
  async locateOnce() {
    if(!navigator.geolocation)throw new Error('Thiết bị chưa hỗ trợ định vị.');
    const p=await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,err=>reject(new Error(this.geoErrorMessage(err))),{enableHighAccuracy:true,timeout:15000,maximumAge:5000}));
    this.recordPosition(p);await this.sendGps();if(this.map)this.map.pan(this.latest);
  }
  startGps() {
    if(!navigator.geolocation){View.toast('Thiết bị không hỗ trợ GPS.');return;}
    this.watch=navigator.geolocation.watchPosition(p=>this.recordPosition(p),e=>{const msg=this.geoErrorMessage(e);const gpsEl=this.root.querySelector('[data-gps]');if(gpsEl)gpsEl.textContent=msg;View.toast(msg);},{enableHighAccuracy:true,maximumAge:5000});
    this.gpsTimer=setInterval(()=>this.sendGps(),Math.max(1000,this.config.driver_gps_interval_sec*1000));
  }
  async sendGps() {
    if(this.sendingGps||!this.latest||Date.now()-this.latestAt>30000||(!this.toggle.checked&&!this.trip))return;
    this.sendingGps=true;const epoch=this.mutationEpoch;
    try{const d=await App.api.post('/api/v1/driver/location',this.latest);this.lastSent=Date.now();
      if(epoch!==this.mutationEpoch||this.mutating)return;
      this.state.driver=d.driver;this.drawMap();
      if(!this.trip&&!d.driver.is_busy){this.setOffers(d.offers||[]);this.renderSelection();this.drawMap();}
    }catch(e){View.toast(e.message);}finally{this.sendingGps=false;}
  }
  drawMap() {
    if(!this.map?.map)return;
    const keys=[],points=[],d=this.state.driver,t=this.displayTrip();
    const driverPoint=d.latitude!=null&&d.longitude!=null?App.MapConfig.point(d):null;
    if(driverPoint){this.map.marker('driver',driverPoint,'Vị trí của tôi');keys.push('driver');points.push(driverPoint);}
    if(t)for(const [key,label] of [['pickup','Lấy món tại quán'],['dropoff','Điểm giao khách']]){this.map.marker(key,t[key],label);keys.push(key);points.push(t[key]);}
    this.map.retain(keys);this.mapPoints=points;
    const focus=t?`${t.preview?'offer':'trip'}:${t.order_id}`:'idle';
    if(this.fittedOrder!==focus&&points.length){this.map.fit(points);this.fittedOrder=focus;}
    if(t){const delivery=t.preview||t.step==='PICKED_UP';this.routeTarget=`${focus}:${delivery?'delivery':'pickup'}`;const from=delivery?t.preview?t.pickup:driverPoint:driverPoint;
      if(from)this.updateRoute(from,delivery?t.dropoff:t.pickup,this.routeTarget);else{this.routeTarget=null;this.map.clearRoute();this.root.querySelector('[data-route-status]').textContent='Chưa có GPS để tính tuyến tới quán. Điểm lấy và giao đã hiển thị trên bản đồ.';}
    }else{this.routeTarget=null;this.map.clearRoute();this.root.querySelector('[data-route-status]').textContent='Chọn một cuốc để xem tuyến đường.';}
  }
  async updateRoute(from,to,target) {
    if(this.routeBusy)return;
    const key=`${target}:${Number(from.latitude).toFixed(3)},${Number(from.longitude).toFixed(3)}`;
    if((this.routeKey===key&&!this.routeFailed&&Date.now()-(this.routeAt||0)<120000)||(this.lastRouteTarget===target&&Date.now()-(this.routeAt||0)<30000))return;
    if(this.lastRouteTarget!==target){this.map.clearRoute();this.root.querySelector('[data-route-status]').textContent='Đang tải tuyến đường…';}
    this.routeBusy=true;this.routeKey=key;this.routeAt=Date.now();this.lastRouteTarget=target;
    try{const url='/api/v1/common/maps/route?'+new URLSearchParams({from_latitude:from.latitude,from_longitude:from.longitude,to_latitude:to.latitude,to_longitude:to.longitude});
      let r;try{r=await App.api.get(url);}catch(e){if(e.status!==429)throw e;await new Promise(resolve=>setTimeout(resolve,1100));if(target!==this.routeTarget)return;r=await App.api.get(url);}
      if(target!==this.routeTarget)return;
      this.routeFailed=false;this.map.polyline(r.points);this.root.querySelector('[data-route-status]').textContent=`Tuyến đường tham khảo: ${r.distance_km} km • khoảng ${Math.ceil(r.duration_minutes)} phút. ${target.endsWith(':delivery')?'Đường tới điểm giao':'Đường tới quán'}. Tuyến ngắn nhất trong các lựa chọn OSRM trả về. © OpenStreetMap / OSRM`;
    }catch(e){this.routeFailed=true;if(target===this.routeTarget){this.map.clearRoute();this.root.querySelector('[data-route-status]').textContent='Chưa tải được tuyến đường. Bản đồ tiếp tục cập nhật GPS; bấm Tải lại tuyến để thử lại.';}}
    finally{this.routeBusy=false;if(this.routeTarget&&this.routeTarget!==target)this.drawMap();}
  }
  async earnings() {
    const q = new URLSearchParams({ page: this.page, page_size: 10 });
    if (this.from) q.set("from_date", this.from);
    if (this.to) q.set("to_date", this.to);
    const [d, w] = await Promise.all([
      App.api.get("/api/v1/driver/earnings?" + q),
      App.api.get("/api/v1/wallet/me"),
    ]);
    this.root.innerHTML = `<h1>Lịch sử chuyến & thu nhập</h1><form data-dates class="app-panel"><div class="app-grid">${View.field("Từ ngày", "from_date", this.from, "date")}${View.field("Đến ngày", "to_date", this.to, "date")}</div><button type="submit">Lọc</button></form><section class="app-grid"><article class="app-card">Thu nhập ròng <p class="app-stat">${View.money(d.net_earnings)}</p>${d.completed_trips} chuyến hoàn tất<p>Thưởng: ${View.money(d.driver_bonus)} • Hoa hồng sàn: ${View.money(d.platform_commission)}</p></article><article class="app-card">Giữ chỗ COD <p class="app-stat">${View.money(w.locked_balance)}</p></article><article class="app-card">Ví khả dụng <p class="app-stat">${View.money(w.available_balance)}</p>Ngưỡng COD ${View.money(w.min_required_balance)}</article></section><section class="app-panel"><h2>Nạp/rút sandbox</h2><p class="app-muted">Chỉ hoạt động khi máy chủ bật sandbox; không chuyển tiền ngân hàng.</p><form data-wallet><div class="app-field-narrow">${View.field("Số tiền", "amount", 100000, "number", 'min="1" required')}</div><div class="app-actions"><button value="topup">Nạp sandbox</button><button value="withdraw">Rút sandbox</button></div></form>${w.transactions.map((t) => `<p>${View.date(t.created_at)} • ${View.escape(t.description)} • ${View.money(t.amount)}</p>`).join("")}</section><section class="app-panel">${d.items.map((t) => `<p>${View.escape(t.order_code)} • ${View.date(t.delivered_at)} • ${t.distance_km} km • Thu nhập ${View.money(t.net_earning)} • Thưởng ${View.money(t.driver_bonus)} • Hoa hồng ${View.money(t.commission)} • COD ${View.money(t.cod_collected)}</p>`).join("") || "<p>Chưa có chuyến hoàn tất trong khoảng này.</p>"}${View.pager(d)}</section>`;
    this.root.querySelector("[data-dates]").onsubmit = (e) => {
      e.preventDefault();
      const v = View.values(e.currentTarget);
      this.from = v.from_date;
      this.to = v.to_date;
      this.page = 1;
      View.run(e.submitter, () => this.earnings());
    };
    this.root.querySelectorAll("[data-page]").forEach(
      (b) =>
        (b.onclick = () => {
          this.page = Number(b.dataset.page);
          View.run(b, () => this.earnings());
        }),
    );
    this.root.querySelector("[data-wallet]").onsubmit = (e) => {
      e.preventDefault();
      const f = e.currentTarget,
        b = e.submitter;
      View.run(b, async () => {
        await App.api.post("/api/v1/wallet/" + b.value, {
          amount: Number(f.elements.amount.value),
        });
        await this.earnings();
        View.toast("Đã cập nhật ví sandbox.");
      });
    };
  }
}
document.addEventListener('DOMContentLoaded',()=>{const root=document.querySelector('[data-driver-view]');if(root)new DriverPortal(root).init();});
