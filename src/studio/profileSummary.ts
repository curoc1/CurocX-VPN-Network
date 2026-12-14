export function summarize(text:string){
 if(text.length>262144||text.includes('\0'))throw Error()
 let section='',peers=0,local=0,privateKey=false,publicKeys=0,routes=0,dns=false,commands=false,v4=false,v6=false
 for(const raw of text.split('\n')){
  const line=raw.split('#')[0].trim().toLowerCase()
  if(!line)continue
  if(line==='[interface]'){section='local';local++;continue}
  if(line==='[peer]'){section='peer';peers++;continue}
  const i=line.indexOf('=')
  if(i<1||!section)throw Error()
  const key=line.slice(0,i).trim(),value=line.slice(i+1).trim()
  if(!value)continue
  if(section==='local'){
   if(key==='privatekey')privateKey=true
   if(key==='dns')dns=true
   if(['preup','postup','predown','postdown'].includes(key))commands=true
  }else if(key==='publickey')publicKeys++
  else if(key==='allowedips'){
   const list=value.split(',').map(s=>s.trim()).filter(Boolean)
   routes+=list.length
   v4 ||= list.includes('0.0.0.0/0')
   v6 ||= list.includes('::/0')
  }
 }
 if(local!==1)throw Error()
 return {peers,routes,dns,commands,v4,v6,privateKey,publicKeys}
}
