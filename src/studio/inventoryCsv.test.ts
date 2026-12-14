import {it,expect} from 'vitest'
import {inventoryCsv} from './inventoryCsv'
it('protects spreadsheet cells and preserves Turkish labels',()=>{
 expect(inventoryCsv(['İşlem','PID'],[[' =x;"a"\n',5]])).toBe('\ufeff"İşlem";"PID"\r\n"\' =x;""a"" ";'+'"5"')
})
