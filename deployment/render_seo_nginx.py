"""Read-only. Write a proposed server block to stdout for operator review."""
from pathlib import Path
import re
import sys


def render(text):
    marker = "    location / {"
    if text.count(marker) != 1 or 'try_files $uri $uri/ /index.html;' not in text:
        raise ValueError('Unexpected SPA fallback')
    if 'StreamVolt R6.2' in text or 'location = / {' in text:
        raise ValueError('Existing SEO or root rule. Review manually.')
    if re.search(r'(?m)^\s*add_header\s', text):
        raise ValueError('Review header inheritance before adding SEO rules')
    api = "    location /api/ {"
    registration = "    location ^~ /api/community-registration/ {"
    if text.count(api) != 1 or text.count(registration) != 1:
        raise ValueError('Expected both R6 production API proxy locations')
    for location in (api, registration):
        text = text.replace(location, location + '\n        add_header X-Robots-Tag "noindex, nofollow" always;')
    return text.replace(marker, Path(__file__).with_name('seo-r62.conf').read_text() + '\n' + marker)


if __name__ == '__main__':
    print(render(Path(sys.argv[1]).read_text()), end='')
