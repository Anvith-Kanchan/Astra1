import { $, main, esc, money, date, badge, label, brand, choices, toast, modal, api, busy, breakdown, timeline, garage } from '/shared.js'

let state, selected, draft, page
const types = ['accident','glass','flood','theft']
const parts = ['metal','plastic','rubber','fibreglass','glass','paint','labour']
const help = {
  DOCS_PENDING:'Tick the remaining documents below as you get them. We’ll check your claim again.',
  MANUAL_REVIEW:'A claims specialist is checking the details. You don’t need to do anything right now.',
  SENIOR_REVIEW:'A senior reviewer is checking your claim. We’ll post the decision here.',
  CUSTOMER_CONFIRMATION_PENDING:'Your renewal discount is worth more than this payout. Choose whether to continue.',
  FAST_TRACK_APPROVED:'Your claim is approved. Contact your garage to arrange the repair.',
  APPROVED:'Your claim is approved. We’ll update this page when payment is complete.',
  REJECTED:'The claims team declined this claim. See their decision in the timeline.',
  AUTO_CLOSED:'We closed this claim after three document reminders. Contact the claims team for help.',
  SETTLED:'Payment is complete. No further action is needed.',
  WITHDRAWN:'You withdrew this claim. No payment will be made.'
}
function header() {
  $('header').innerHTML = `<nav>${brand}<span class="divider">Motor claims</span><i></i>
    <button class="plain" id="help">Help</button>${state?'<button class="soft" id="exit">Sign out</button>':''}</nav>`
  $('#help').onclick = ()=>modal(`<h2>Claim help</h2><p>Find the policy number on your insurance certificate and the registration on your vehicle’s RC.</p>
    <p>File with what you have. You can add missing documents later from the claim timeline.</p>
    <h3>Demo policies</h3><p>Use MP-1006 with KA-03-LM-4321, or MP-1001 with KA-01-AB-1234 to try adding missing documents.</p>`)
  if(state) $('#exit').onclick = e=>busy(e.target, async()=>{
    await api('logout',{}); sessionStorage.removeItem('token'); location.reload()
  })
}
function login() {
  header()
  main.innerHTML = `<section class="welcome">
    <div class="scene"><div class="intro"><span class="eyebrow">Motor insurance</span>
      <h1>Back on the road,<br>one step at a time.</h1>
      <p>File a claim, see your estimated payout and track every update in one place.</p></div>
      <img src="/drive.svg" alt=""></div>
    <div class="access"><form id="login"><h2>Find your policy</h2>
      <p>Enter your details to file or track a claim.</p>
      <label>Policy number<input name="policy" required placeholder="MP-1006" maxlength="24" autocapitalize="characters"></label>
      <label>Vehicle registration<input name="vehicle" required placeholder="KA-03-LM-4321" maxlength="24" autocapitalize="characters"></label>
      <button class="wide">Continue <span>→</span></button>
      <button type="button" id="demo" class="plain wide">Use demo policy</button>
    </form></div></section>
    <footer>SureDrive motor insurance &nbsp; · &nbsp; Demo only &nbsp; · &nbsp; 12 Dec 2026</footer>`
  $('#demo').onclick = ()=>{
    $('#login').policy.value='MP-1006'
    $('#login').vehicle.value='KA-03-LM-4321'
    $('#login button').focus()
  }
  $('#login').onsubmit = e=>{
    e.preventDefault()
    busy(e.submitter,async()=>{
      const f = e.target
      sessionStorage.token = (await api('policy',{policy_no:f.policy.value,reg_no:f.vehicle.value})).token
      await load()
    })
  }
}
async function load(id) {
  state = await api('me')
  header()
  selected = id
  id ? detail() : home()
}
const back = '<button id="back" class="plain">← &nbsp; My claims</button>'
function home() {
  selected=null
  page='home'
  const p=state.policy
  main.innerHTML=`<div class="wrap"><section class="hero"><div><span class="eyebrow">${p.policy_no} &nbsp; / &nbsp; ${p.vehicle.reg_no}</span>
    <h1>Hi, ${esc(p.holder_first_name)}</h1><p>${esc(p.vehicle.make_model)} · ${state.now.slice(0,10)>p.end_date?"Expired":"Covered until"} ${date(p.end_date)}</p>
    <button id="new">＋ &nbsp; File a claim</button></div><img src="/drive.svg" alt=""></section>
    <div class="row heading"><h2>My claims</h2><button class="plain" id="refresh">↻ Refresh</button></div>
    <section class="panel list">${state.claims.map(c=>`<button class="claim" data-id="${esc(c.claim_id)}">
      <span><strong>${label(c.claim_type)} claim</strong><small>${esc(c.claim_id)} · ${date(c.incident_date)}</small></span>
      ${badge(c.status)}<b>›</b></button>`).join('')||'<p>Nothing filed yet. Start a claim above when you need to.</p>'}</section>
    <footer>Demo date · ${date(state.now)}</footer></div>`
  $('#refresh').onclick=e=>busy(e.target,()=>load())
  document.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>{selected=b.dataset.id;detail()})
  $('#new').onclick=()=>{
    const nearby=Object.values(state.garages).find(g=>g.city===p.city)
    draft={policy_no:p.policy_no,claim_type:'accident',incident_date:state.now.slice(0,10),description:'',
      declarations:{cause:'collision'},documents_submitted:[],garage_id:nearby?.garage_id||'',estimate:[]}
    wizard(1)
  }
}
function checks(docs, checked=[]) {
  return `<div class="checks">${docs.map(d=>`<label><input type="checkbox" name="doc" value="${d}" ${checked.includes(d)?'checked':''}>${label(d)}</label>`).join('')}</div>`
}
const picked = ()=>Array.from(document.querySelectorAll('[name=doc]:checked'),x=>x.value)
function line(l={}) {
  const row=document.createElement('div')
  row.className='line'
  row.innerHTML=`<input required maxlength="100" aria-label="Item" placeholder="e.g. Bumper" value="${esc(l.item)}">
    <select aria-label="Material">${choices(parts,l.part_type||'plastic')}</select>
    <input required type="number" min="1" max="100000000" aria-label="Amount in rupees" placeholder="₹ Amount" value="${l.amount_inr||''}">
    <button type="button" class="plain" aria-label="Remove item">×</button>`
  row.querySelector('button').onclick=()=>row.remove()
  $('#lines').append(row)
}
const lineEditor=`<h3>Repair estimate</h3><p>Enter one line per part or service, in whole rupees.</p>
  <div id="lines"></div><button type="button" class="soft" id="add">＋ Add item</button>`
function readLines() {
  return Array.from(document.querySelectorAll('.line'),row=>{
    const [item,part,amount]=row.children
    return {item:item.value,part_type:part.value,amount_inr:Number(amount.value)}
  })
}
function incident() {
  const d=draft.declarations
  return `<h2>What happened?</h2><p>Tell us about the incident involving your ${esc(state.policy.vehicle.make_model)}.</p>
    <div class="grid"><label>Claim type<select name="kind">${choices(types,draft.claim_type)}</select></label>
    <label>Incident date<input type="date" name="day" required max="${state.now.slice(0,10)}" value="${draft.incident_date}"></label></div>
    <label>Description<textarea name="story" placeholder="Where were you and what was damaged?" maxlength="2000" required>${esc(draft.description)}</textarea></label>
    <label>Cause<select name="cause">${choices(['collision','theft','flood','broken_glass','fire','mechanical_breakdown','electrical_breakdown','wear_and_tear','other'],d.cause)}</select></label>
    <h3>Do any of these apply?</h3><p>Leave unchecked if none apply.</p>
    <div class="checks stack">
    <label><input type="checkbox" name="licence" ${d.driver_had_valid_licence===false?'checked':''}>Driver had no valid licence</label>
    <label><input type="checkbox" name="alcohol" ${d.alcohol_involved?'checked':''}>Alcohol or drugs were involved</label>
    <label><input type="checkbox" name="business" ${d.commercial_use?'checked':''}>Vehicle was in commercial use</label></div>`
}
function evidence() {
  const theft=draft.claim_type==='theft'
  const garages=Object.values(state.garages).sort((a,b)=>Number(b.city===state.policy.city)-Number(a.city===state.policy.city))
  return `<h2>What do you have so far?</h2><p>You can file now and add anything missing later.</p>
    ${theft?'':`<label>Garage<select name="garage" required><option value="">Choose a garage</option>
    ${garages.map(g=>`<option value="${g.garage_id}" ${g.garage_id===draft.garage_id?'selected':''}>${g.name} · ${g.city} · ${g.network?'Cashless':'Reimbursement'}</option>`).join('')}</select></label>
    <p id="mode"></p>`}
    <h3>Documents on hand</h3>${checks(state.required[draft.claim_type],draft.documents_submitted)}
    ${theft?'':lineEditor}`
}
function advisory(c) {
  return c.status==='CUSTOMER_CONFIRMATION_PENDING'?`<div class="notice"><b>Keep ₹${(c.ncb_inr-c.estimated_payable_inr).toLocaleString('en-IN')} more by skipping this claim</b>
    <p>Your payout would be ${money(c.estimated_payable_inr)}. A paid claim would cost you ${money(c.ncb_inr)} in no-claim bonus at renewal.</p></div>`:
    c.ncb_inr?`<p>A paid claim removes your ${money(c.ncb_inr)} no-claim discount at renewal.</p>`:''
}
function wizard(step, result) {
  page='form'
  main.innerHTML=`<section class="narrow">${back}
    <div class="steps">${['Incident','Evidence','Review'].map((s,i)=>`<span class="${step>i?'on':''}">${i+1} · ${s}</span>`).join('')}</div>
    <form class="panel" id="claim">${step===1?incident():step===2?evidence():`<h2>Check your claim</h2>
    <p>${label(draft.claim_type)} · ${date(draft.incident_date)}<br>${esc(draft.description)}</p>
    <p>${garage(state.garages[draft.garage_id])}</p>
    ${result.missing_documents.length?`<div class="notice">Still needed · ${result.missing_documents.map(label).join(', ')}</div>`:''}
    ${breakdown(result)}${advisory(result)}<p>This estimate can change after review. Filing creates a claim.</p>`}
    <div class="row actions">${step>1?'<button class="plain" type="button" id="prev">← Back</button>':'<span></span>'}
    <button>${['','Continue →','Review claim →','File claim'][step]}</button></div></form></section>`
  scrollTo(0,0)
  $('#back').onclick=home
  const f=$('#claim')
  if(step===1) f.kind.onchange=()=>f.cause.value=({accident:'collision',theft:'theft',glass:'broken_glass',flood:'flood'})[f.kind.value]
  if($('#add')) {
    f.garage.onchange=()=>$('#mode').textContent=state.garages[f.garage.value]?.network?'The insurer pays the garage directly for covered repairs.':'Pay the garage first and claim reimbursement.'
    f.garage.onchange()
    $('#add').onclick=()=>line()
    draft.estimate.forEach(line)
  }
  function capture() {
    if(step===2) Object.assign(draft,{documents_submitted:picked(),estimate:readLines(),garage_id:f.garage?.value||null})
  }
  if(step>1) $('#prev').onclick=()=>{capture();wizard(step-1)}
  f.onsubmit=e=>{
    e.preventDefault()
    busy(e.submitter,async()=>{
      if(step===1) {
        if(draft.claim_type!==f.kind.value) {draft.documents_submitted=[];draft.estimate=[]}
        Object.assign(draft,{claim_type:f.kind.value,incident_date:f.day.value,description:f.story.value,
          declarations:{cause:f.cause.value,driver_had_valid_licence:!f.licence.checked,
          alcohol_involved:f.alcohol.checked,commercial_use:f.business.checked}})
        wizard(2)
      } else if(step===2) {
        capture()
        wizard(3,await api('preview',draft))
      } else {
        const result=await api('file',draft)
        toast('Claim filed · '+result.claim_id)
        await load(result.claim_id)
      }
    })
  }
}
function detail() {
  page='detail'
  const c=state.claims.find(x=>x.claim_id===selected)
  if(!c) return home()
  const docs=c.status==='DOCS_PENDING', ncb=c.status==='CUSTOMER_CONFIRMATION_PENDING'
  main.innerHTML=`<div class="wrap">${back}<div class="row heading"><h2>${label(c.claim_type)} · ${esc(c.claim_id)}</h2><button id="reload" class="plain">↻ Refresh</button></div>
    <div class="columns"><div><section class="panel">${badge(c.status)}<p>${help[c.status]||''}</p>
    ${docs?`<form>${checks(c.missing_documents)}${!c.estimate.length&&c.missing_documents.includes('REPAIR_ESTIMATE')?lineEditor:''}
    <div class="actions"><button>Submit documents</button></div></form>`:''}
    ${ncb?`${advisory(c)}<form class="row"><button value="continue">Continue claim</button><button value="withdraw" class="soft">Withdraw claim</button></form>`:''}
    </section><section class="panel"><h3>Payment details</h3>${breakdown(c)}<p>${garage(state.garages[c.garage_id])}</p></section>
    <section class="panel"><h3>Incident · ${date(c.incident_date)}</h3><p>${esc(c.description)}</p></section></div>
    <section class="panel"><h3>Claim timeline</h3>${timeline(c)}</section></div></div>`
  $('#back').onclick=home
  $('#reload').onclick=e=>busy(e.target,()=>load(selected))
  if($('#add')) $('#add').onclick=()=>line()
  if($('form')) $('form').onsubmit=e=>{
    e.preventDefault()
    const choice=e.submitter.value
    if(choice==='withdraw'&&!confirm('Withdraw this claim? This can’t be undone.')) return
    busy(e.submitter,async()=>{
      await api('respond',{claim_id:selected,version:c.version,choice,documents:picked(),estimate:readLines()})
      await load(selected);toast('Claim updated')
    })
  }
}
if(sessionStorage.token) busy(null,()=>load())
else login()
setInterval(async()=>{
  if(document.hidden||!state||page==='form'||$('form :checked')||$('.line')) return
  const before=state
  try {
    const fresh=await api('me')
    const versions=s=>s.claims.map(c=>c.claim_id+':'+c.version).join()
    if(before===state && page!=='form' && versions(fresh)!==versions(state)) {
      state=fresh; selected?detail():home()
    }
  } catch { /* manual refresh reports connection errors */ }
},5000)
