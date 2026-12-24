import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { metadata, pages, origin } from '../../dashboard/src/services/siteSeo.ts'
import { resolveSiteSurface } from '../../dashboard/src/services/dashboardRoutes.ts'

const read = path => readFileSync(new URL('../../' + path, import.meta.url), 'utf8')
const dist = name => read('dashboard/dist/' + name)
test('four public documents have unique metadata and absolute preview URLs', () => {
  assert.deepEqual([...pages.keys()], ['/', '/features', '/privacy', '/terms'])
  const titles = new Set()
  for (const path of pages.keys()) {
    assert.equal(resolveSiteSurface(path, ''), 'public')
    const html = dist('sv-' + (path.slice(1) || 'home') + '.html')
    assert.ok(html.includes(metadata(path)))
    assert.equal(html.match(/<title\b/g).length, 1)
    titles.add(html.match(/<title[^>]*>([^<]+)/)[1])
    assert.ok(html.includes('rel="canonical" href="' + origin + path + '"'))
    assert.ok(html.includes('property="og:url" content="' + origin + path + '"'))
    assert.ok(html.includes('property="og:image" content="' + origin + '/streamvolt-share.png"'))
    assert.match(html, /twitter:card/)
    assert.match(html, /name="description"/)
    assert.doesNotMatch(html, /noindex|@gmail|localhost|token=/)
    assert.ok(html.includes(dist('index.html').match(/src="\/assets\/[^"]+"/)[0]))
    if (path === '/') {
      const schema = JSON.parse(html.match(/application\/ld\+json">([^<]+)/)[1])
      assert.deepEqual(schema['@graph'].map(node => node['@type']), ['WebSite','Organization'])
    } else assert.doesNotMatch(html, /ld\+json/)
  }
  assert.equal(titles.size, 4)
})
test('public sitemap only, crawlable noindex, original branding', () => {
  assert.deepEqual([...dist('sitemap.xml').matchAll(/<loc>(.*?)<\/loc>/g)].map(m=>m[1]),
    [...pages.keys()].map(path=>origin+path))
  assert.equal(dist('robots.txt'), 'User-agent: *\nAllow: /\nSitemap: '+origin+'/sitemap.xml\n')
  const card = readFileSync(new URL('../../dashboard/dist/streamvolt-share.png',import.meta.url))
  assert.deepEqual([card.readUInt32BE(16),card.readUInt32BE(20)], [1200,630])
})
test('private fallback and overlay URLs have no public metadata', () => {
  assert.match(dist('index.html'), /noindex,nofollow/)
  assert.doesNotMatch(dist('index.html'), /canonical|og:|twitter:|ld\+json/)
  for (const url of ['/streamer/login','/platform/login','/bad','/?overlay=test','/?kcms-overlay=test']) {
    const u = new URL(url, origin)
    assert.notEqual(resolveSiteSurface(u.pathname,u.search),'public')
    assert.match(metadata(url), /noindex/)
  }
  assert.ok(read('deployment/nginx.conf').includes(read('deployment/seo-r62.conf').trim()))
})
