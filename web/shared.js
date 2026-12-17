export const $ = s => document.querySelector(s)
export const main = $('main')
export const esc = v => String(v ?? '').replace(/[&<>"']/g, x => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[x]))
export const money = n => n == null ? 'Under review' : '₹' + n.toLocaleString('en-IN')
export const date = s => new Date(s).toLocaleDateString('en-IN', {day:'numeric',month:'short',year:'numeric'})
export const time = s => date(s) + ' · ' + s.slice(11,16)
const labels = {
  RC:'Registration certificate', FIR:'Police report (FIR)', BOTH_KEYS:'Both keys',
  PHOTOS:'Damage photos', DRIVING_LICENCE:'Driving licence', REPAIR_ESTIMATE:'Repair estimate',
  CUSTOMER_CONFIRMATION_PENDING:'Your decision', REJECT_RECOMMENDED:'Check rejection',
  DOCS_PENDING:'Documents needed', FAST_TRACK_APPROVED:'Fast-track approved',
  MANUAL_REVIEW:'In review', SENIOR_REVIEW:'Senior review', AUTO_CLOSED:'Closed automatically'
}
export const label = s => labels[s] || esc(s.charAt(0).toUpperCase()+s.slice(1).toLowerCase().replaceAll('_',' '))
export const badge = s => `<span class="badge ${esc(s)}">${label(s)}</span>`
export const brand = `<div class="brand"><img src="/logo.svg" width="35" height="35" alt="">Astra</div>`
export const choices = (values, current) => values.map(v=>`<option value="${esc(v)}" ${v===current?'selected':''}>${label(v)}</option>`).join('')
let timer
export function toast(message) {
  clearTimeout(timer)
  $('#toast').textContent = message
  $('#toast').hidden = false
  timer = setTimeout(()=>$('#toast').hidden=true,4800)
}
export function modal(html) {
  $('article').innerHTML = html
  $('dialog').showModal()
}
$('#close').onclick = ()=>$('dialog').close()
export async function api(path, data) {
  const headers = {}
  if(sessionStorage.token) headers.Authorization = 'Bearer ' + sessionStorage.token
  if(data) headers['Content-Type'] = 'application/json'
  const response = await fetch(`http://${location.hostname}:8000/api/${path}`, {
    method:data?'POST':'GET', headers, body:JSON.stringify(data)
  })
  const result = await response.json()
  if(response.status === 401) {
    sessionStorage.removeItem('token')
    location.reload()
  }
  if(!response.ok) throw new Error(result.error)
  return result
}
export async function busy(el, fn) {
  if(el?.disabled) return
  if(el) el.disabled = true
  try { await fn() } catch(e) { toast(e.message) }
  finally { if(el) el.disabled = false }
}
export function breakdown(c) {
  if(c.estimated_payable_inr == null) return '<p>A reviewer will confirm your coverage before we show an amount.</p>'
  if(c.status==='REJECTED') return '<p>No payment was approved.</p>'
  if(!c.gross_inr) return '<p>We’ll calculate your payout once you add an estimate.</p>'
  const theft = c.claim_type === 'theft'
  return `<div class="amounts">
  <div>${theft?'Insured value':'Garage estimate'}<b>${money(c.gross_inr)}</b></div>
  ${theft?'':`<details><summary>Depreciation ${c.zero_dep_applied?'· waived':''}<b>− ${money(c.gross_inr-c.net_paise/100)}</b></summary>
    ${c.lines.map(l=>`<div><span>${esc(l.item)} · ${label(l.part_type)} · ${l.rate}% off</span><span>${money(l.amount_inr)} → ${money(l.net_paise/100)}</span></div>`).join('')}
  </details>`}
  <div>Policy deductible<b>− ${money(Math.min(1000,c.net_paise/100))}</b></div>
  ${c.rule==='R1'||c.rule==='R2'?'<p>Coverage check overrides the calculation.</p>':''}
  ${c.net_paise/100-1000>c.estimated_payable_inr+.5 && !['R1','R2'].includes(c.rule)?'<p>Limited to the insured value.</p>':''}
  <div class="total">Estimated payout<b>${money(c.estimated_payable_inr)}</b></div>
  ${c.approved_amount_inr!=null?`<div>Approved amount<b>${money(c.approved_amount_inr)}</b></div>`:''}
  </div>`
}
export function timeline(c) {
  return `<ol class="timeline"><li><b>Claim reported</b><small>${time(c.reported_at)}</small></li>
  ${c.events.map(e=>`<li><b>${label(e.status)}</b><small>${time(e.at)} · ${esc(e.actor)}</small>
  ${e.note?`<p>${esc(e.note)}</p>`:''}</li>`).join('')}</ol>`
}
export function garage(g) {
  return g ? `${esc(g.name)} · ${g.network?'Cashless repair':'Pay first, then claim reimbursement'}` : 'No garage needed'
}
