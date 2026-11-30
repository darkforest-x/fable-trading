(() => {
  'use strict';
  const sheet = document.getElementById('practice-sheet');
  if (!sheet || typeof sheet.showModal !== 'function') return;

  const prefix = 'spike-action-check/v1/';
  const legacy = 'spike-practice-v2/attempt/';
  const labels = {met: '做到了', miss: '有偏离', unclear: '暂不判断', absent: '这次没遇到'};
  const oldLabels = {open: '待核对', met: '按约做到', miss: '偏离约定', insufficient: '依据不足', unknown: '事前依据缺失', absent: '未遇到'};
  const date = new Intl.DateTimeFormat('zh-CN', {dateStyle: 'short', timeStyle: 'short'});
  const cards = [...document.querySelectorAll('.scenario')];
  const byId = new Map(cards.map(card => [card.id, card]));
  const history = document.getElementById('sheet-history');
  const compose = document.getElementById('sheet-compose');
  const switchView = document.getElementById('sheet-switch');
  const draft = document.getElementById('practice-note');
  const addNote = document.getElementById('add-note');
  const status = document.getElementById('sheet-status');
  const drafts = new Map();
  let rowsByCard = new Map();
  let current;
  let view;
  let opener;

  function readRecords() {
    const grouped = new Map();
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        if (!key || !(key.startsWith(prefix) || key.startsWith(legacy))) continue;
        let item;
        try { item = JSON.parse(localStorage.getItem(key)); } catch { continue; }
        if (!item) continue;
        const old = key.startsWith(legacy);
        const subject = old ? 'case-' + item.subject : item.subject;
        const time = old ? item.at : item.time;
        if (key !== (old ? legacy : prefix) + item.id || !byId.has(subject) ||
            !Number.isFinite(time) || Math.abs(time) > 8640000000000000) continue;
        if (old ? item.mode !== 'live' : !Object.hasOwn(labels, item.result)) continue;
        const records = grouped.get(subject) || [];
        records.push({item, key, old, time});
        grouped.set(subject, records);
      }
    } catch { return; }
    for (const records of grouped.values()) records.sort((a,b) => b.time - a.time);
    rowsByCard = grouped;
  }
  function records(card) { return rowsByCard.get(card.id) || []; }
  function element(tag, text, className) {
    const el = document.createElement(tag);
    el.textContent = text;
    if (className) el.className = className;
    return el;
  }
  function control(text, action) {
    const button = element('button', text);
    button.type = 'button';
    button.addEventListener('click', action);
    return button;
  }
  function refreshLink(card) {
    const link = card.querySelector('.past-practice');
    const n = records(card).length;
    link.hidden = !n;
    link.textContent = n ? '练习记录 · ' + n : '';
    const receipt = card.querySelector('.practice-receipt');
    if (receipt.dataset.key && !records(card).some(row => row.key === receipt.dataset.key)) {
      receipt.replaceChildren();
      delete receipt.dataset.key;
    }
  }
  function showDraft(visible) {
    document.getElementById('draft-note').hidden = !visible;
    addNote.setAttribute('aria-expanded', String(visible));
  }
  addNote.addEventListener('click', () => {
    const visible = addNote.getAttribute('aria-expanded') !== 'true';
    showDraft(visible);
    if (visible) draft.focus();
  });
  draft.addEventListener('input', () => drafts.set(current.id, draft.value));

  function erase(key, card, feedback) {
    try { localStorage.removeItem(key); } catch {
      feedback.textContent = '未能撤销，请检查浏览器存储设置。'; return;
    }
    readRecords();
    refreshLink(card);
    if (sheet.open) {
      display(records(card).length ? 'history' : 'compose');
      document.getElementById('sheet-close').focus();
    }
    feedback.textContent = '已撤销';
  }
  function noteEditor(entry, row) {
    const field = element('label', '当时我是怎么做的？', 'sheet-note');
    const input = document.createElement('textarea');
    input.maxLength = 400; input.rows = 2; input.value = row.item.note || '';
    field.append(input);
    const actions = element('div', '', 'log-actions');
    actions.append(control('保存备注', () => {
      try {
        const existing = JSON.parse(localStorage.getItem(row.key));
        if (!existing) { readRecords(); refreshLink(current); display('history'); status.textContent = '这条记录已撤销。'; return; }
        existing.note = input.value.trim();
        localStorage.setItem(row.key, JSON.stringify(existing));
      } catch { status.textContent = '备注未保存，请检查浏览器存储设置。'; return; }
      readRecords(); display('history'); status.textContent = '备注已保存。';
      document.getElementById('sheet-close').focus();
    }), control('取消', () => { display('history'); document.getElementById('sheet-close').focus(); }));
    entry.replaceChildren(field, actions); input.focus();
  }
  function showHistory() {
    const rows = records(current);
    history.replaceChildren();
    const counted = rows.filter(r => !r.old && ['met','miss'].includes(r.item.result));
    if (counted.length) history.append(element('p','已判断 ' + counted.length + ' 次，其中做到 ' + counted.filter(r => r.item.result === 'met').length + ' 次','history-count'));
    for (const row of rows) {
      const item = row.item;
      const entry = document.createElement('article');
      const header = element('div','','log-caption');
      header.append(element('strong', (row.old ? oldLabels : labels)[item.result] || '原记录'), element('time',date.format(row.time)));
      entry.append(header);
      if (row.old) {
        for (const [key, label] of [['goal','当时的目标'],['proof','当时的标准'],['evidence','当时的依据'],['intent','事前想法'],['actual','实际选择'],['nextAction','下次想练的事']]) {
          if (typeof item[key] === 'string' && item[key]) entry.append(element('p',label + '　' + item[key],'log-note'));
        }
      } else {
        if (item.note) entry.append(element('p',item.note,'log-note'));
        if (item.standard) entry.append(element('p','当时的标准　' + item.standard,'log-standard'));
        const actions = element('div','','log-actions');
        actions.append(control(item.note ? '修改备注' : '补一句想法',() => noteEditor(entry,row)),control('撤销这条记录',() => erase(row.key,current,status)));
        entry.append(actions);
      }
      history.append(entry);
    }
  }
  function display(nextView) {
    const n = records(current).length;
    view = nextView === 'history' && n ? 'history' : 'compose';
    compose.hidden = view !== 'compose';
    history.hidden = view !== 'history';
    document.getElementById('sheet-label').textContent = view === 'history' ? '练习记录' : '记一次练习';
    document.getElementById('practice-title').textContent = current.querySelector('.action-title').textContent;
    document.getElementById('sheet-hint').textContent = view === 'history' ? '仅存此浏览器' : '点选即保存 · 仅存此浏览器';
    switchView.hidden = !n;
    switchView.textContent = view === 'history' ? '记一次练习' : '练习记录 · ' + n;
    status.textContent = '';
    if (view === 'history') showHistory();
    else { draft.value = drafts.get(current.id) || ''; showDraft(Boolean(draft.value)); }
  }
  function open(card, button, nextView) {
    current = card; opener = button;
    readRecords(); refreshLink(card); display(nextView);
    sheet.showModal(); sheet.scrollTop = 0;
    document.getElementById('sheet-close').focus({preventScroll:true});
  }
  switchView.addEventListener('click', () => { display(view === 'compose' ? 'history' : 'compose'); sheet.scrollTop = 0; });
  document.getElementById('sheet-close').addEventListener('click', () => sheet.close());
  sheet.addEventListener('click', e => { if (e.target === sheet) {
    const b = sheet.getBoundingClientRect();
    if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) sheet.close();
  }});
  sheet.addEventListener('close', () => {
    if (!sheet.open) (opener?.hidden ? current.querySelector('.record-practice') : opener)?.focus({preventScroll:true});
  });
  for (const button of compose.querySelectorAll('[data-outcome]')) {
    button.addEventListener('click', () => {
      if (!sheet.open) return;
      const card = current, result = button.dataset.outcome;
      const id = typeof crypto.randomUUID === 'function' ? crypto.randomUUID() : Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8,'0')).join('');
      const row = {id, subject:card.id, result, time:Date.now(), note:draft.value.trim(), standard:card.querySelector('.criterion p').textContent};
      const key = prefix + id;
      try { localStorage.setItem(key,JSON.stringify(row)); } catch { status.textContent = '这次未保存，请检查浏览器存储设置。'; return; }
      drafts.delete(card.id);
      readRecords(); refreshLink(card); sheet.close();
      const receipt = card.querySelector('.practice-receipt');
      receipt.dataset.key = key;
      receipt.replaceChildren(element('span','已记下 · ' + labels[result]),control('撤销',() => erase(key,card,receipt)));
    });
  }
  readRecords();
  for (const card of cards) {
    card.querySelector('.practice-tools').hidden = false;
    const record = card.querySelector('.record-practice'), past = card.querySelector('.past-practice');
    record.addEventListener('click', () => open(card,record,'compose'));
    past.addEventListener('click', () => open(card,past,'history'));
    refreshLink(card);
  }
  window.addEventListener('storage', event => {
    if (event.key !== null && !event.key.startsWith(prefix) && !event.key.startsWith(legacy)) return;
    readRecords(); cards.forEach(refreshLink);
    if (sheet.open && view === 'history' && !history.querySelector('textarea')) display('history');
  });
})();
