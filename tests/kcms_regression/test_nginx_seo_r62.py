from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[2]
render = runpy.run_path(str(ROOT / 'deployment/render_seo_nginx.py'))['render']
sample = """server {
    location ^~ /api/community-registration/ {
        access_log off;
        proxy_pass http://127.0.0.1:8000/community-registration/;
    }
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;
    }
    location / {
        try_files $uri $uri/ /index.html;
    }
}
"""


class PreviewTests(unittest.TestCase):
    def test_preserves_proxy_settings_and_spa(self):
        candidate = render(sample)
        self.assertEqual(candidate.count('X-Robots-Tag'), 2)
        self.assertIn('(kcms-)?overlay', candidate)
        snippet = (ROOT / 'deployment/seo-r62.conf').read_text()
        self.assertEqual(sample, candidate.replace(snippet+'\n','').replace(
            '\n        add_header X-Robots-Tag "noindex, nofollow" always;', ''))

    def test_rejects_unrecognized_or_already_patched_config(self):
        for text in [render(sample), sample.replace('/api/', '/other/'),
                     sample.replace('access_log off;', 'add_header Example value;'), '']:
            with self.assertRaises(ValueError):
                render(text)


if __name__ == '__main__':
    unittest.main()
