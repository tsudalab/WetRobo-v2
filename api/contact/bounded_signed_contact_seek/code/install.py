"""Install the additive contact-search API with exact backups, 2026-10-12.

No hardware access. Existing public methods and unrelated edits are preserved.
"""
import argparse
import hashlib
import json
from pathlib import Path


METHODS = '''    def plan_contact_descent(self, max_descent_m, camera, **options):
        """Preview a bounded contact search; no actuator commands."""
        from hub.contact_seek import plan_contact_descent
        return plan_contact_descent(self, max_descent_m, camera, **options)

    def descend_until_contact(self, max_descent_m, camera, **options):
        """Stop at a load-change candidate; does not certify table contact."""
        from hub.contact_seek import descend_until_contact
        return descend_until_contact(self, max_descent_m, camera, **options)

'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    motion = a.hub_root/'hub/motion.py'
    before = motion.read_text()
    if '    def descend_until_contact(' in before:
        after = before
        if METHODS not in before:
            raise RuntimeError('Existing contact API differs; review before replacement')
    else:
        marker = '    def plan_tool_roll('
        if before.count(marker) != 1:
            raise RuntimeError('Unexpected public API layout')
        after = before.replace(marker, METHODS+marker,1)
    source = Path(__file__).with_name('contact_seek.py').read_bytes()
    compile(source,'contact_seek.py','exec')
    compile(after,'motion.py','exec')
    (a.output/'baseline_motion.py').write_text(before)
    (a.output/'proposed_motion.py').write_text(after)
    target = a.hub_root/'hub/contact_seek.py'
    if target.exists():
        (a.output/'baseline_contact_seek.py').write_bytes(target.read_bytes())
    target.write_bytes(source)
    helper = Path(__file__).with_name('reviewed_scene.py').read_bytes()
    compile(helper,'contact_seek_review.py','exec')
    (a.hub_root/'hub/contact_seek_review.py').write_bytes(helper)
    motion.write_text(after)
    result = {'motion_sha256': hashlib.sha256(after.encode()).hexdigest(),
              'contact_seek_sha256': hashlib.sha256(source).hexdigest(), 'hardware_motion': False}
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
