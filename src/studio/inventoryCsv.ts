export function inventoryCsv(head:string[],rows:(string|number)[][]){
 const cell=(value:string|number)=>{
  let text=String(value).replace(/[\r\n\t]/g,' ')
  if(/^\s*[=+@-]/.test(text))text="'"+text
  return '"'+text.replace(/"/g,'""')+'"'
 }
 return '\ufeff'+[head,...rows].map(r=>r.map(cell).join(';')).join('\r\n')
}
