"""Source inventory guard for the UI-only consistency batch."""
from pathlib import Path
import re
import unittest
ROOT=Path(__file__).resolve().parents[2]/'dashboard'/'src'
class UiScope(unittest.TestCase):
    def test_all_dropdowns_and_tables_use_shared_controls(self):
        files=[p for p in ROOT.rglob('*.tsx') if p.name!='UiControls.tsx']
        sources='\n'.join(p.read_text(encoding='utf-8') for p in files)
        self.assertGreaterEqual(len(re.findall(r'<ThemedSelect\b',sources)),39)
        self.assertGreaterEqual(len(re.findall(r'<ResponsiveTable\b',sources)),25)
        self.assertNotRegex(sources,r'<(?:select|table)\b')
    def test_slot_helper_and_reel_markup(self):
        src=(ROOT/'components'/'SlotQueuePage.tsx').read_text(encoding='utf-8')
        text='Select the slot-request announcement channel in Streamer Settings. This page keeps the command and cooldown options.'
        self.assertEqual(src.count(text),1)
        self.assertRegex(src,r'</ThemedSelect><small className="sv-input-description">'+re.escape(text))
        app=(ROOT/'App.tsx').read_text(encoding='utf-8')
        self.assertIn('startVerifiedReel(reelTrackRef.current, () => finishGiveawayReveal(reveal))',app)
        self.assertIn('data-reel-landing={i === winnerReveal.landingIndex',app)
        self.assertIn('title={revealedWinners}',app)
    def test_palette_and_layout_contract(self):
        css=(ROOT/'ui-consistency.css').read_text(encoding='utf-8')
        noir=(ROOT/'noir-volt.css').read_text(encoding='utf-8')
        self.assertNotRegex(css,r'overflow-x\s*:\s*hidden|(?:linear|radial|conic)-gradient\(')
        self.assertIn('--primary-button:#accf69',noir)
        self.assertIn('--secondary-button:#7d88d0',noir)
        self.assertIn('::picker(select)',css)
        self.assertIn('container-type:inline-size',css)
        self.assertIn('kcms-command-workspace {align-items:stretch}',css)
if __name__=='__main__': unittest.main(verbosity=2)
