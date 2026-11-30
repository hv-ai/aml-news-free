/* Pure data helpers shared by the desk interface and its regression tests. */
(function(root){
 const labels={all:'All risks',aml:'AML',fraud:'Fraud',credit:'Credit'};
 function publishersFor(item){return [item.publisher,...(item.also_published_by||[]).map(o=>o.publisher)]}
 function select(items,f={}){const words=(f.query||'').toLowerCase().trim().split(/\s+/).filter(Boolean);return items.filter(i=>(!f.risk||f.risk==='all'||(i.categories||[]).includes(f.risk))&&(!f.publisher||f.publisher==='all'||publishersFor(i).includes(f.publisher))&&(!f.from||i.published_date>=f.from)&&(!f.to||i.published_date<=f.to)&&words.every(w=>(i.title+' '+(i.description||'')+' '+(i.also_published_by||[]).map(o=>o.title+' '+o.publisher).join(' ')).toLowerCase().includes(w)));}
 function counts(items){return {all:items.length,...Object.fromEntries(['aml','fraud','credit'].map(c=>[c,items.filter(i=>(i.categories||[]).includes(c)).length]))};}
 function months(items){return [...new Set(items.map(i=>i.published_date.slice(0,7)))].sort().reverse();}
 function cell(value){const s=String(value??'');return '"'+(s.trimStart().match(/^[=+\-@]/)?"'":'')+s.replaceAll('"','""')+'"';}
 function csv(items){return '\ufeff'+[['Title','Publisher','Publication date','Topics','Source URL','Also published by','Additional source URLs'],...items.map(i=>[i.title,i.publisher,i.published_date,(i.categories||[]).map(c=>labels[c]).join(', '),i.url,(i.also_published_by||[]).map(o=>o.publisher).join('; '),(i.also_published_by||[]).map(o=>o.url).join('; ')])].map(row=>row.map(cell).join(',')).join('\r\n');}
 function publicUrl(value){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password?u.href:null}catch{return null}}
 const api={labels,publishersFor,select,counts,months,csv,publicUrl};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.NewsCore=api;
})(typeof window==='undefined'?globalThis:window);
