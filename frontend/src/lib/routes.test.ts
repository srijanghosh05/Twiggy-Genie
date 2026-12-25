import { describe, expect, it } from 'vitest'
import { API_PREFIXES, paths, patterns } from './routes'
import viteConfig from '../../vite.config.ts?raw'

const owns = (path: string) => API_PREFIXES.some((p) => path === p || path.startsWith(`${p}/`))

describe('routes', () => {
  it('no page path is under an API prefix (a refresh there would hit the backend)', () => {
    const pages = [paths.home, paths.chat('x'), paths.login, paths.signup, paths.profile, paths.orders, paths.order('x'),
      patterns.chat, patterns.order]
    for (const p of pages) expect(owns(p), p).toBe(false)
    expect(owns('/orders/1')).toBe(true) // the check itself works
  })

  it('the dev proxy forwards exactly the API prefixes', () => {
    const list = /const proxied = \[([^\]]*)\]/.exec(viteConfig)?.[1] ?? ''
    expect(list.split(',').map((x) => x.trim().replace(/'/g, '')).filter(Boolean)).toEqual([...API_PREFIXES])
  })
})
