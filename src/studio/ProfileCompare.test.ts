import { expect, it } from 'vitest'
import { summarize } from './profileSummary'
import { profileDifferences, profileWarnings } from './ProfileCompare'

it('compares derived fields without returning keys, commands or route contents', () => {
  const a = summarize('[Interface]\nPrivateKey=secret-a\n[Peer]\nPublicKey=secret-aa\nAllowedIPs=10.12.0.0/16')
  const b = summarize('[Interface]\nPrivateKey=secret-b\nDNS=8.8.8.8\n[Peer]\nPublicKey=secret-bb\nAllowedIPs=0.0.0.0/0')
  const rows = profileDifferences(a,b)
  expect(rows.filter(row => row.changed).map(row => row.key)).toEqual(['v4','dns'])
  expect(JSON.stringify(rows)).not.toMatch(/secret-|10\.12\.|8\.8\./)
})

it('flags command fields, default IPv6 routing and potentially missing keys', () => {
  const summary = summarize('[Interface]\nPostUp=secret-command\n[Peer]\nAllowedIPs=::/0')
  const warnings = profileWarnings(summary)
  expect(warnings).toHaveLength(3)
  expect(warnings[1]).toContain('IPv6')
  expect(warnings.join(' ')).not.toContain('secret-command')
})
