"""Offline contracts for Discord hunt prediction integration."""
import unittest
from pathlib import Path
from decimal import Decimal
ROOT = Path(__file__).resolve().parents[2]

class HuntPredictionsContract(unittest.TestCase):
    def test_new_model_and_migration(self):
        model = (ROOT/'backend/app/models/hunt_prediction.py').read_text(encoding="utf-8")
        migration = (ROOT/'backend/alembic/versions/f24b7d0136a2_discord_hunt_predictions.py').read_text(encoding="utf-8")
        self.assertIn('uq_hunt_guess_category_member', model)
        self.assertIn('down_revision = "e82c3b2d71f4"', migration)
    def test_submission_restricted_to_approved_users(self):
        bot=(ROOT/'discord_bot/hunt_predictions.py').read_text(encoding="utf-8")
        self.assertIn('status="approved"', bot)
        self.assertIn('with_for_update()', bot)
        self.assertIn('timeout=None', bot)
    def test_distinct_balance_and_x_sources(self):
        api=(ROOT/'backend/app/api/hunt_predictions.py').read_text(encoding="utf-8")
        self.assertIn('event.final_balance = calculated_balance(hunt)', api)
        self.assertIn('event.final_highest_x = highest.quantize(Decimal("0.01"))', api)
        self.assertNotIn('final_balance = data.final_balance', api)
        self.assertIn('winners(rows, "balance", Decimal(event.final_balance))', api)
        self.assertIn('winners(rows, "highest_x", Decimal(event.final_highest_x))', api)
        self.assertIn('highest_multiplier(hunt)', api)
        self.assertIn('abs(Decimal(str(r.value)) - target)', api)
    def test_dashboard_button_labels(self):
        discord=(ROOT/'discord_bot/hunt_predictions.py').read_text(encoding="utf-8")
        self.assertIn('Guess Balance', discord)
        self.assertIn('Guess Highest X', discord)
    def test_routes_tenant_scoped(self):
        api=(ROOT/'backend/app/api/hunt_predictions.py').read_text(encoding="utf-8")
        self.assertIn('streamer_id=account.streamer_id', api)
        self.assertIn('require_roles(', api)


class RevisedLayoutContract(unittest.TestCase):
    def test_sidebar_not_hunt_panel(self):
        app=(ROOT/'dashboard/src/App.tsx').read_text(encoding='utf-8')
        hunt=(ROOT/'dashboard/src/components/HuntsTournamentsPage.tsx').read_text(encoding='utf-8')
        assert 'Discord Predictions</button>' in app
        assert 'HuntPredictionsPanel' not in hunt

    def test_auto_close_on_start(self):
        code=(ROOT/'backend/app/api/bonus_hunts.py').read_text(encoding='utf-8')
        assert 'previous == "planned" and data.status == "active"' in code
        assert 'prediction.status = "closed"' in code

    def test_guess_edit_and_channel_settings(self):
        code=(ROOT/'backend/app/api/hunt_predictions.py').read_text(encoding='utf-8')
        assert 'def edit_guess(' in code and 'def save_prediction_settings(' in code
        assert 'hunt.status != "planned"' in code
        assert 'channel_id=channel_id' in code
