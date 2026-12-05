(() => {
  if (window !== top || !/(^|\.)(douyin\.com|iesdouyin\.com|kuaishou\.com|gifshow\.com)$/.test(location.hostname)) return;
  const handle = HANDLE_VALUE;
  if (window.__studioHandle === handle) return;
  navigator.mediaDevices.setCaptureHandleConfig({handle, permittedOrigins:[STUDIO_ORIGIN]});
  window.__studioHandle = handle;
  const row = '[data-e2e="chat-message"], .webcast-chatroom___item, .chat-info, .chat-item, .comment-item, [class*="chat-message-item"], [class*="commentItem"], [class*="comment-item"]';
  const area = '[data-e2e*="chatroom"], [class*="chatroom"], [class*="chat-list"], [class*="comment-list"], [class*="chatList"], [class*="commentList"], [class*="chat-history"]';
  let manualList = null;
  const manualStats = {};
  const seen = new WeakMap();
  let events = [];
  function collect(el) {
    if (!el || !el.isConnected || !el.getClientRects().length) return;
    const text = (el.innerText || '').replace(/\s+/g, ' ').trim();
    if (!text || text.length > 1200 || seen.get(el) === text) return;
    const parts = text.match(/^(.{1,100}?)[：:]\s*(.+)$/u);
    const user = el.querySelector('[class*="username" i],[class*="user-name"],[class*="nickname" i], [class*="userName"]');
    const author = user?.innerText?.trim().replace(/[：:]$/, '') || parts?.[1]?.trim();
    const content = user && text.includes(user.innerText.trim()) ? text.slice(text.indexOf(user.innerText.trim()) + user.innerText.trim().length).replace(/^\s*[：:]?\s*/, '') : parts?.[2];
    if (!author || !content || author === '系统提示') return;
    seen.set(el, text);
    events.push({time:Date.now(), author, text:content});
  }
  function nearest(el) {
    if (manualList?.contains(el)) {
      let item = el;
      while (item && item.parentElement !== manualList) item=item.parentElement;
      if (item) return item;
    }
    const known = el.closest(row);
    if (known) return known;
    const container = el.closest(area);
    if (!container) return null;
    for (let node=el; node && node!==container; node=node.parentElement) {
      const t=node.innerText || '';
      if (/^.{1,100}?[：:]\s*\S/s.test(t.trim()) && t.length<1200) return node;
    }
    return null;
  }
  function watch() {
    if (!document.body) return;
    new MutationObserver(records => {
      const candidates=new Set();
      for (const record of records) {
        const nodes = record.type==='characterData' ? [record.target.parentElement] : record.addedNodes;
        for (const n of nodes) {
          const el=n.nodeType===1 ? n : n.parentElement;
          if (!el) continue;
          const parent=nearest(el);
          if (parent) candidates.add(parent);
          else el.querySelectorAll(row).forEach(child=>candidates.add(child));
        }
      }
      candidates.forEach(collect);
    }).observe(document.body,{childList:true,subtree:true,characterData:true});
  }
  document.body ? watch() : document.addEventListener('DOMContentLoaded',watch,{once:true});
  const num = '(\\d[\\d,.]*(?:万|亿|[wWkK])?\\+?)';
  function readStats() {
    const stats={};
    const candidates = document.querySelectorAll('[data-e2e*="count"],[class*="count" i],[class*="audience" i],[class*="like" i],[class*="watch" i],[title],[aria-label],header, [class*="room-info"],[class*="roomInfo"],[class*="viewer" i]');
    const fields=[['online','在线人数|人在线|在线观众|在线'],['likes','本场点赞|获赞|点赞数|点赞|人次点赞'],['views','累计观看人数|累计观看|观看人次|人次观看']];
    function parse(text) {
      if (!text || text.length>150) return;
      for (const [field,label] of fields) {
        if (stats[field]) continue;
        const before=text.match(new RegExp(num+'\\s*(?:'+label+')'));
        const after=text.match(new RegExp('(?:'+label+')\\s*[：:·]?\\s*'+num));
        if (before || after) stats[field]=(before || after)[1];
      }
    }
    for (const el of candidates) {
      if (!el.getClientRects().length || el.closest(area+','+row)) continue;
      const t=(el.innerText || '').trim();
      parse(t); parse(el.title+' '+t); parse((el.getAttribute('aria-label') || '')+' '+t);
      const tag=el.getAttribute('data-e2e');
      if (/^\d[\d.,万亿wWkK+]*$/.test(t)) {
        if (tag==='live-room-audience' || tag==='live-room-user-count') stats.online=t;
        if (tag==='live-room-like-count') stats.likes=t;
      }
    }
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    let node;
    while ((node=walker.nextNode())) {
      if (!/在线|获赞|点赞|累计观看|观看人次|人次观看/.test(node.nodeValue)) continue;
      const el=node.parentElement;
      if (!el || el.closest('script,style,'+area+','+row) || !el.getClientRects().length) continue;
      parse(el.innerText);
      parse(el.parentElement?.innerText);
    }
    for (const [field, el] of Object.entries(manualStats)) {
      const match = el.isConnected && (el.innerText || '').match(new RegExp(num));
      if (match) stats[field] = match[1];
    }
    return stats;
  }
  let cancelPick;
  window.__studioPick=field=>{
    cancelPick?.();
    const tip=document.createElement('div');
    const outline=document.createElement('div');
    tip.style.cssText='position:fixed;top:16px;left:50%;transform:translateX(-50%);padding:12px 20px;background:#ffd12d;color:#141414;border-radius:8px;font:600 16px sans-serif;z-index:2147483647;pointer-events:none';
    outline.style.cssText='position:fixed;border:2px solid #ffd12d;z-index:2147483646;pointer-events:none;box-sizing:border-box';
    tip.textContent=field==='chat'?'点一条包含昵称和冒号的完整弹幕，Esc 取消':'点选要记录的数字，Esc 取消';
    document.body.append(tip,outline);
    function target(el){
      if (field==='chat') {
        const known=el.closest(row);
        if (known) return known;
        for(let n=el;n && n!==document.body;n=n.parentElement) {
          if (/^.{1,100}?[：:]\s*\S/s.test((n.innerText||'').trim()) && n.innerText.length<1200) return n;
        }
        return null;
      }
      return (el.innerText||'').trim().length<70 && /\d/.test(el.innerText) ? el : null;
    }
    function move(e){
      const el=target(e.target);
      outline.hidden=!el;
      if(!el)return;
      const r=el.getBoundingClientRect();
      Object.assign(outline.style,{left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
    }
    function done(){
      document.removeEventListener('mousemove',move,true);
      document.removeEventListener('click',pick,true);
      document.removeEventListener('keydown',key,true);
      tip.remove();outline.remove();cancelPick=null;
    }
    function key(e){if(e.key==='Escape'){e.stopImmediatePropagation();done()}}
    function pick(e){
      e.preventDefault();e.stopImmediatePropagation();
      const el=target(e.target);
      if(!el)return;
      if(field==='chat') {
        let item=el;
        // A message may be wrapped in a single-child list item.
        while(item.parentElement && item.parentElement!==document.body && item.parentElement.children.length===1 && item.parentElement.innerText.trim()===el.innerText.trim())item=item.parentElement;
        manualList=item.parentElement;
      } else manualStats[field]=el;
      done();
    }
    cancelPick=done;
    document.addEventListener('click',pick,true);document.addEventListener('mousemove',move,true);document.addEventListener('keydown',key,true);
  };
  window.__studioRead=()=> {
    const result={time:Date.now(),events,stats:readStats(),playing:[...document.querySelectorAll('video')].some(v=>!v.paused && v.readyState>=2)};
    events=[];
    return result;
  };
})();
