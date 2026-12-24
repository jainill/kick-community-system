import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Plugin } from 'vite'
import { pages, metadata, origin } from './src/services/siteSeo.ts'

export function seoBuild(): Plugin {
  let fixed = false
  return {
    name: 'streamvolt-public-pages',
    apply: 'build',
    configResolved(config) {
      fixed = ['platform', 'streamer'].includes(config.env.VITE_KCMS_SURFACE)
    },
    writeBundle(options) {
      if (!options.dir) throw new Error('Missing dashboard output directory')
      const file = (name: string) => join(options.dir!, name)
      const html = readFileSync(file('index.html'), 'utf8')
      const marker = '<title>StreamVolt</title>'
      if (html.split(marker).length !== 2) throw new Error('Unexpected dashboard title')
      const paths = fixed ? [] : Array.from(pages.keys())
      for (const path of paths) {
        const slug = path.slice(1) || 'home'
        writeFileSync(file('sv-' + slug + '.html'), html.replace(marker, () => metadata(path)))
      }
      // The SPA fallback is also used by private dashboards, unknown paths and OBS.
      writeFileSync(file('index.html'), html.replace(marker, metadata('')))
      const entries = paths.map(path => '  <url><loc>' + origin + path + '</loc></url>').join('\n')
      if (!fixed) writeFileSync(file('sitemap.xml'),
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + entries + '\n</urlset>\n')
      writeFileSync(file('robots.txt'), 'User-agent: *\nAllow: /\n' +
        (fixed ? '' : 'Sitemap: ' + origin + '/sitemap.xml\n'))
    },
  }
}
