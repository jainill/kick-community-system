// Only static, public copy is allowed here. Never include a viewer, query or token.
export const origin = 'https://streamvolt.dpdns.org'
export const pages = new Map<string, [string, string]>([
  ['/', ['StreamVolt | Kick and Discord Community Management',
    'Run Kick giveaways, automate chat, manage viewer rewards and connect Discord registration and notifications from one StreamVolt dashboard.']],
  ['/features', ['Streamer Tools for Kick, Discord and OBS | StreamVolt',
    'Explore chat commands, timers, giveaways, points, the rewards shop, slot queues, bonus hunt predictions, tournaments and live OBS overlays.']],
  ['/privacy', ['Privacy Notice | StreamVolt',
    'Learn how StreamVolt handles community registration, account information, security checks and privacy requests.']],
  ['/terms', ['Service Terms | StreamVolt',
    'Read the terms for StreamVolt dashboard access, community management, promotions and account security.']],
])

function escapeHtml(value: string) {
  return value.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
}

export function metadata(path: string) {
  const page = pages.get(path)
  if (!page) return '<title>StreamVolt</title><meta name="robots" content="noindex,nofollow">'
  const [title, description] = page.map(escapeHtml)
  const url = origin + path
  const image = origin + '/streamvolt-share.png'
  const tags = [
    `<title>${title}</title>`,
    `<link rel="canonical" href="${url}">`,
    `<meta name="description" content="${description}">`,
    '<meta property="og:type" content="website">',
    '<meta property="og:site_name" content="StreamVolt">',
    `<meta property="og:url" content="${url}">`,
    `<meta property="og:title" content="${title}">`,
    `<meta property="og:description" content="${description}">`,
    `<meta property="og:image" content="${image}">`,
    '<meta property="og:image:width" content="1200">',
    '<meta property="og:image:height" content="630">',
    '<meta property="og:image:alt" content="StreamVolt community tools for Kick and Discord">',
    '<meta name="twitter:card" content="summary_large_image">',
    `<meta name="twitter:title" content="${title}">`,
    `<meta name="twitter:description" content="${description}">`,
    `<meta name="twitter:image" content="${image}">`,
  ]
  if (path === '/') {
    const schema = { '@context': 'https://schema.org', '@graph': [
      { '@type': 'WebSite', name: 'StreamVolt', url, publisher: { '@id': url + '#brand' } },
      { '@type': 'Organization', '@id': url + '#brand', name: 'StreamVolt', url, logo: origin + '/streamvolt-icon.png' },
    ] }
    tags.push(`<script type="application/ld+json">${JSON.stringify(schema)}</script>`)
  }
  return tags.join('\n').replace(/<(title|link|meta|script)\b/g, '<$1 data-sv-seo')
}
