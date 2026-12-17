import { $, main, esc, money, date, time, badge, label, brand, choices, toast, modal, api, busy, breakdown, timeline, garage } from '/shared.js'

let state, selected, filter='all', query='', status='', sort='priority'
const reviews=['MANUAL_REVIEW','SENIOR_REVIEW']
const closed=['REJECTED','SETTLED','WITHDRAWN','AUTO_CLOSED']
const age=c=>(new Date(state.now)-new Date(c.status_updated_at))/3600000
const overdue=c=>reviews.includes(c.status)&&age(c)>48
const filters={
  all:['All claims',()=>true],
  review:['Needs review',c=>reviews.includes(c.status)||c.status==='REJECT_RECOMMENDED'],
  sla:['Overdue',overdue],
  pending:['Waiting on customer',c=>['DOCS_PENDING','CUSTOMER_CONFIRMATION_PENDING'].includes(c.status)]
}
const priority=c=>overdue(c)?0:filters.review[1](c)?1:closed.includes(c.status)?3:2
const sorts={
  priority:(a,b)=>priority(a)-priority(b)||age(b)-age(a),
  newest:(a,b)=>b.reported_at.localeCompare(a.reported_at),
  longest_wait:(a,b)=>age(b)-age(a),
  payout:(a,b)=>b.estimated_payable_inr-a.estimated_payable_inr
}
const amount=c=>c.approved_amount_inr??c.estimated_payable_inr
function render() {
  $('header').innerHTML=`<nav>${brand}<span class="divider">Operations</span><i></i>
    <button class="plain" id="sla">Run SLA check</button><span class="avatar" title="Claims team">CT</span></nav>`
  $('#sla').onclick=e=>busy(e.target,async()=>{
    const actions=(await api('admin/run-sla',{now:state.now})).actions
    await load()
    modal(`<h2>SLA check</h2><p>${time(state.now)} IST</p>${actions.map(a=>`<p>${esc(a.claim_id)} · ${label(a.action)}</p>`).join('')||'<p>No new actions due.</p>'}`)
  })
  if(selected) return detail()
  main.innerHTML=`<div class="row heading"><div><h1>Claims queue</h1><small>${time(state.now)} IST · Updates every 5 seconds</small></div>
    <button class="soft" id="refresh">↻ Refresh</button></div>
    <section class="metrics">${Object.entries(filters).map(([key,[title,fn]])=>`<button data-key="${key}" class="${filter===key?'active':''}">
      ${title}<strong>${state.claims.filter(fn).length}</strong></button>`).join('')}</section>
    <section class="panel queue"><div class="toolbar"><input type="search" aria-label="Search" placeholder="Search claim, policy, name or vehicle" value="${esc(query)}">
    <select id="status" aria-label="Status"><option value="">All statuses</option>${choices([...new Set(state.claims.map(c=>c.status))],status)}</select>
    <select id="sort" aria-label="Sort by">${choices(Object.keys(sorts),sort)}</select></div>
    <div class="table"><table><thead><tr><th>Claim</th><th>Policyholder</th><th>Status</th><th>In status</th><th>Payout</th><th></th></tr></thead><tbody></tbody></table></div><div id="count"></div></section>`
  $('#refresh').onclick=e=>busy(e.target,load)
  document.querySelectorAll('[data-key]').forEach(b=>b.onclick=()=>{filter=b.dataset.key;status='';render()})
  $('input').oninput=e=>{query=e.target.value;rows()}
  $('#status').onchange=e=>{status=e.target.value;rows()}
  $('#sort').onchange=e=>{sort=e.target.value;rows()}
  rows()
}
function rows() {
  const matches=state.claims.filter(c=>filters[filter][1](c)&&(!status||c.status===status)&&
    [c.claim_id,c.policy_no,c.policy.holder_first_name,c.policy.vehicle.reg_no,c.policy.vehicle.make_model,c.claim_type]
      .join(' ').toLowerCase().includes(query.trim().toLowerCase())).sort(sorts[sort])
  $('tbody').innerHTML=matches.map(c=>`<tr data-id="${esc(c.claim_id)}"><td><button class="plain">${esc(c.claim_id)}</button><small>${label(c.claim_type)} · ${date(c.incident_date)}</small></td>
    <td><b>${esc(c.policy.holder_first_name)}</b><small>${c.policy_no} · ${esc(c.policy.vehicle.make_model)}</small></td>
    <td>${badge(c.status)}</td><td class="${overdue(c)?'danger':''}">${closed.includes(c.status)?'—':Math.max(0,Math.floor(age(c)))+'h'}
    ${overdue(c)?'<small>Overdue</small>':''}</td><td><b>${money(amount(c))}</b></td><td>›</td></tr>`).join('')
  $('#count').innerHTML=matches.length?`${matches.length} of ${state.claims.length} claims`:'No matching claims. <button class="plain">Clear filters</button>'
  if(!matches.length) $('#count button').onclick=()=>{query=status='';filter='all';render()}
  document.querySelectorAll('tr[data-id]').forEach(row=>row.onclick=()=>{selected=row.dataset.id;detail();scrollTo(0,0)})
}
function detail() {
  const c=state.claims.find(x=>x.claim_id===selected)
  if(!c) {selected=null;return render()}
  const p=c.policy, d=c.declarations
  main.innerHTML=`<button id="back" class="plain">← &nbsp; Claims queue</button>
  <div class="heading row"><h1>${esc(selected)} · ${label(c.claim_type)}</h1>${badge(c.status)}</div>
  <div class="columns"><div>
  <section class="panel"><span class="eyebrow">${c.seed?'Seed · recalculated':'Triage'} / ${c.rule}</span>
    <h3>${esc(c.reason)}</h3><p>Rule outcome · ${label(c.triaged_as)} &nbsp; / &nbsp; Current · ${label(c.status)}</p>
    ${c.flags.map(badge).join(' ')}
  </section>
  <section class="panel"><h3>${esc(p.holder_first_name)} · ${esc(p.city)} · ${p.policy_no}</h3>
    <p>${esc(p.vehicle.make_model)} · ${p.vehicle.reg_no} · ${c.age_months} months old</p>
    <p>${date(p.start_date)} – ${date(p.end_date)} · IDV ${money(p.idv_inr)}<br>Zero depreciation · ${p.zero_dep_addon?c.prior_approvals+' prior approvals':'No add-on'} · NCB ${p.ncb_percent}% (${money(c.ncb_inr)})</p>
    <hr><h3>Incident · ${date(c.incident_date)}</h3><p>${esc(c.description)}</p>
    <p>${label(d.cause)} · ${d.driver_had_valid_licence?'Valid licence':'No licence'} · ${d.commercial_use?'Commercial':'Private'} · ${d.alcohol_involved||d.drugs_involved?'Alcohol or drugs':'No alcohol or drugs declared'}</p>
    <p>${garage(state.garages[c.garage_id])}</p></section>
  <section class="panel"><h3>Documents</h3>${state.required[c.claim_type].map(doc=>c.documents_submitted.includes(doc)?`<p>✓ &nbsp; ${label(doc)}</p>`:`<p class="danger">Missing · ${label(doc)}</p>`).join('')}
    <small>${c.reminders_sent} of 3 reminders sent</small></section>
  <section class="panel"><h3>Estimate</h3>${breakdown(c)}</section>
  </div><div>
  <section class="panel"><h3>Review claim</h3>
    <form><label>Action<select id="action"><option value="">Add internal note</option><option value="MESSAGE">Send customer update</option>${choices(c.options)}</select></label>
    <label id="noteLabel" for="note">Internal note</label><textarea id="note" maxlength="1500" required placeholder="Record what you checked"></textarea>
    <button class="wide">Save note</button></form></section>
  <div id="assistant"></div>
  <section class="panel"><h3>Audit trail</h3>${timeline(c)}</section>
  <section class="panel"><h3>Notification outbox</h3>${c.outbox.map(m=>`<p><b>${label(m.template)}</b> · ${m.to}<small>${time(m.at)}</small>
    ${esc(Object.entries(m).slice(3).map(([k,v])=>label(k)+' '+v).join(' · '))}</p>`).join('')||'<p>No messages queued.</p>'}</section>
  </div></div>`
  $('#back').onclick=()=>{selected=null;busy(null,load)}
  if(reviews.includes(c.status)) assistant(c)
  $('#action').onchange=e=>{
    const change=e.target.value
    $('#noteLabel').textContent=change?'Message visible to customer':'Internal note'
    $('form button').textContent=change==='MESSAGE'?'Review & send':change?'Confirm & update claim':'Save note'
    $('#note').placeholder=change?'Explain the decision to the customer':'Record what you checked'
  }
  $('form').onsubmit=e=>{
    e.preventDefault()
    const target=$('#action').value
    if(target==='MESSAGE'&&!confirm('Share this update on the customer timeline?')) return
    if(target&&target!=='MESSAGE'&&!confirm(`Change ${selected} to “${label(target)}” and share this message with the customer?`)) return
    busy(e.submitter,async()=>{
      await api('review',{claim_id:selected,version:c.version,status:target==='MESSAGE'?'':target,share:target==='MESSAGE',note:$('#note').value})
      await load()
      toast(target?'Claim updated':'Internal note saved')
    })
  }
}
async function load() {
  state=await api('queue')
  render()
}
busy(null,load)
setInterval(async()=>{
  if(selected||document.hidden||document.activeElement.closest('.queue')||$('dialog').open) return
  try {
    const fresh=await api('queue')
    if(!selected && !document.activeElement.closest('.queue')) {state=fresh;render()}
  } catch { /* manual refresh reports errors */ }
},5000)

function assistant(c) {
  const box=$('#assistant')
  box.innerHTML=`<section class="panel"><span class="eyebrow">Review copilot</span>
    <h3>Check the evidence</h3><p>Get a recommendation and a draft. Only you can send an update or change the claim.</p>
    <button class="soft" id="investigate">Review ${esc(c.claim_id)}</button><div id="result"></div></section>`
  $('#investigate').onclick=e=>busy(e.target, async()=>{
    const result=$('#result')
    result.innerHTML='<p>Checking policy, claim history, estimate and flags…</p>'
    let answer
    try {
      answer=await api('copilot',{claim_id:c.claim_id,version:c.version})
    } catch(error) {
      result.innerHTML='<p>Review unavailable. Refresh the claim and retry.</p>'
      throw error
    }
    result.innerHTML=`<hr><small>${esc(answer.source)}</small><p><b>${esc(answer.recommendation)}</b></p>
      ${answer.reasons.map(r=>`<p>${esc(r)}</p>`).join('')}
      <details><summary>Tool calls (${Object.keys(answer.tools).length})</summary>
      ${Object.entries(answer.tools).map(([name,data])=>`<h4>${esc(name)}()</h4><pre>${esc(JSON.stringify(data,null,2))}</pre>`).join('')}</details>
      <label>Customer draft<textarea id="draft" maxlength="1500">${esc(answer.draft)}</textarea></label>
      <div class="row"><button id="use" class="soft">Use draft</button><button id="discard" class="plain">Discard</button></div>`
    box.querySelector('#discard').onclick=()=>{result.innerHTML='';toast('Draft discarded')}
    box.querySelector('#use').onclick=()=>{
      if($('#note').value&&!confirm('Replace your current note with this draft?')) return
      $('#action').value='MESSAGE'
      $('#action').dispatchEvent(new Event('change'))
      $('#note').value=box.querySelector('#draft').value
      $('#note').focus()
      toast('Draft ready for your review. Nothing sent yet.')
    }
  })
}
