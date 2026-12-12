
import sys; sys.path.insert(0,'.')
from fundana import health
n = '{"nav_date": "2026-12-11", "universe": 8742, "blocked_by": "no_deferral_needed", "effective_date": "2026-12-11", "effective_coverage_pct": 96.38, "reason": "no_effective_nav_date", "by_date": [{"date": "2026-12-11", "funds": 8111, "coverage_pct": 92.78}]}'
print(health.classify('failed', notes=n))
print(health.classify('skipped', notes='{"reason": "coverage_below_publish_threshold", "blocked_by": ["due_coverage_below_97"]}'))
print(health.classify('failed'))
print(health.classify('locked_out', reason='lock_held'))
