'use strict';
// Small progressive enhancement layer. Native navigation remains fully functional.
const evidenceDialog=document.getElementById('evidence-dialog');
let evidenceTrigger=null;
document.addEventListener('click',event=>{
  const trigger=event.target.closest('[data-explain]');
  if(trigger){if(typeof evidenceDialog.showModal!=='function'){location.href='/methodology#school-ranking';return}evidenceTrigger=trigger;evidenceDialog.showModal();evidenceDialog.querySelector('[data-dialog-close]').focus()}
  if(event.target.closest('[data-dialog-close]'))evidenceDialog.close();
  if(event.target===evidenceDialog){const r=evidenceDialog.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)evidenceDialog.close()}
});
evidenceDialog.addEventListener('close',()=>{if(evidenceTrigger?.isConnected)evidenceTrigger.focus();evidenceTrigger=null});
// Give users a meaningful title on direct navigations. School profiles replace it.
const routeTitle={'/schools':'School decision matrix','/map':'School map','/compare':'Compare schools','/research':'Research insights','/policy':'Education & neighborhood evidence','/methodology':'Methods and sources','/status':'Data status','/about':'Project brief','/team':'Team research','/help':'User guide','/privacy':'Privacy and transparency','/decision':'Decision studio','/nearby':'Nearby campuses','/family-report':'Decision report','/trends':'Longitudinal evidence'}[location.pathname.replace(/\/$/,'')];
if(routeTitle)document.title=routeTitle+' — iFindMySchool';

// A short in-page reading guide for the long evidence workspace. No new data,
// network requests, history entries or duplicated scoring logic.
function mountEvidenceGuide(){
  if(location.pathname.replace(/\/$/,'')!=='/policy')return;
  const root=document.getElementById('main');
  const education=root.querySelector(':scope > section.section');
  const traffic=root.querySelector('#public-traffic');
  const research=root.querySelector(':scope > section.section.card');
  if(!education||!traffic||!research)return;
  const guide=document.createElement('nav');guide.className='evidence-guide';guide.setAttribute('aria-label','On this evidence page');
  const label=document.createElement('span');label.className='guide-label';label.textContent='On this page';guide.append(label);
  for(const [target,title,tone] of [[education,'Education','0'],[traffic,'Neighborhood','4'],[research,'Advanced research','1']]){
    const button=document.createElement('button');button.type='button';button.className='guide-button tone-'+tone;button.textContent=title;
    button.addEventListener('click',()=>{const disclosure=target.querySelector(':scope > details');if(disclosure)disclosure.open=true;const heading=target.querySelector('h2,summary')||target;heading.setAttribute('tabindex','-1');heading.focus({preventScroll:true});target.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});});guide.append(button);
  }
  education.before(guide);
}
