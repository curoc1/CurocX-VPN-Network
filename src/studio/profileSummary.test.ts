import {it,expect} from 'vitest'
import {summarize} from './profileSummary'
it('limits summaries to counts and flags',()=>{
 const s=summarize('[Interface]\r\nPrivateKey=secret=\nDNS=example\nPostUp=secret\n[Peer]\nPublicKey=secret\nAllowedIPs=0.0.0.0/0, ::/0 # test')
 expect(s).toEqual({peers:1,routes:2,dns:true,commands:true,v4:true,v6:true,privateKey:true,publicKeys:1})
})
it('distinguishes partial routes and rejects unrelated inputs',()=>{
 expect(summarize('[Interface]\n[Peer]\nAllowedIPs=192.0.2.0/24').v4).toBe(false)
 for(const x of ['','secret','[Interface]\n[Interface]','x'.repeat(262145)])expect(()=>summarize(x)).toThrow()
})
